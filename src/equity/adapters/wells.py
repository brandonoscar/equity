"""Oil and gas wells as state regulators (and the USGS orphaned well database) publish them on
public ArcGIS map services, one YAML per source in config/wells/. Each well record becomes one
oil_gas_well row (V0041): identifiers, operator, type, status, dates, the orphan / abandoned
list where the publisher keeps one, and the publisher's point in WGS84. docs/definitions.md
defines every column; docs/sources/wells-minerals.md lists the sources and what is blocked.

Config keys:
  source_id, state        the source and its state (postal code); a multi-state source sets
                          state: US and state_field (a field holding the full state name)
  title, publisher        the layer's title and who publishes it (for the source row)
  layers                  [{key, url, orphan}]: each ArcGIS layer read; key is the row's
                          publisher_layer; orphan (orphaned | abandoned) marks every row of a
                          layer that is itself a published orphan / abandoned list
  oid_field               the layer's object id field (default OBJECTID)
  page_size, window       rows per page (<= the layer's maxRecordCount) and object ids per
                          partition (default 25000)
  min_interval_s          seconds between requests to the host (default 1.0)
  uid                     the field(s) whose value keys a well within the layer (joined '-')
  fields                  {column: publisher field}: the oil_gas_well columns read as published
                          (api, permit_number, well_name, well_number, lease_name, field_name,
                          operator_name, operator_id, well_type, well_type_code, status,
                          status_code, status_date, orphan_program_status, permit_date,
                          spud_date, completion_date, plug_date, last_production_date,
                          last_production_year, cum_oil_bbl, cum_gas_mcf, cum_water_bbl,
                          total_depth_ft, well_config, unconventional, mineral_lease_type,
                          mineral_owner_type, federal_mineral_rights, surface_owner_type)
  regex_fields            {column: {field, pattern}}: the pattern's first group in the field
                          (a date printed inside a notes field)
  api                     {prefix: 'NN', pad: N}: how api10 is read from the api field: its
                          digits (left-padded to `pad` when the publisher stores the number
                          as an integer that lost leading zeros); 10 or more digits give the
                          first 10; exactly 8 digits (county + sequence, as PA permits and TX
                          RRC numbers print them) take `prefix`, the state's API code. A
                          result whose first two digits are not the well's state's API code
                          is not kept (api10 NULL; api_raw keeps what was published).
                          type_field / type_value: read the api field only on rows whose
                          type_field equals type_value (a column naming the identifier kind)
  county                  {name: field} (a county name), {code: field} (the publisher's county
                          number, which is the FIPS county code) or {api: true} (digits 3-5
                          of api10); the county's FIPS is looked up in the Census 2020 table,
                          and stays NULL when the value is not a county of the state
  null_dates              dates the publisher prints for 'no date' (PA 1800-01-01, NM
                          9999-12-31): stored as NULL
  orphan_values           {field, values: {published value: orphaned | abandoned}}: the exact
                          published statuses that name a well orphaned or abandoned
  pii                     fields pseudonymized when recording fixtures (well and lease names
                          are often a landowner's or lessor's name)
  operator_fields         operator name fields, also pseudonymized in fixtures (business names
                          often carry a founder's personal name)
  terms                   {url, summary, checked_on, robots_checked_on}

Partitions: per layer, the layer's object ids (one returnIdsOnly query) cut into windows of
`window` ids, so a window is read as pages of `page_size` in object-id order.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.arcgis import ArcGISQuery, fetch_all, get_json
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.geo import county_by_fips, county_by_name
from equity.schema.enums import WELL_ORPHAN_LISTS

WELLS_DIR = CONFIG_DIR / "wells"

# API Bulletin D12A state codes (the first two digits of an API well number).
API_STATE_CODES: dict[str, str] = {
    "AL": "01", "AZ": "02", "AR": "03", "CA": "04", "CO": "05", "CT": "06", "DE": "07",
    "DC": "08", "FL": "09", "GA": "10", "ID": "11", "IL": "12", "IN": "13", "IA": "14",
    "KS": "15", "KY": "16", "LA": "17", "ME": "18", "MD": "19", "MA": "20", "MI": "21",
    "MN": "22", "MS": "23", "MO": "24", "MT": "25", "NE": "26", "NV": "27", "NH": "28",
    "NJ": "29", "NM": "30", "NY": "31", "NC": "32", "ND": "33", "OH": "34", "OK": "35",
    "OR": "36", "PA": "37", "RI": "38", "SC": "39", "SD": "40", "TN": "41", "TX": "42",
    "UT": "43", "VT": "44", "VA": "45", "WA": "46", "WV": "47", "WI": "48", "WY": "49",
    "AK": "50", "HI": "51",
}  # fmt: skip

STATE_NAMES: dict[str, str] = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR", "CALIFORNIA": "CA",
    "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE", "DISTRICT OF COLUMBIA": "DC",
    "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID", "ILLINOIS": "IL",
    "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS", "KENTUCKY": "KY", "LOUISIANA": "LA",
    "MAINE": "ME", "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI",
    "MINNESOTA": "MN", "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT",
    "NEBRASKA": "NE", "NEVADA": "NV", "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ",
    "NEW MEXICO": "NM", "NEW YORK": "NY", "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND",
    "OHIO": "OH", "OKLAHOMA": "OK", "OREGON": "OR", "PENNSYLVANIA": "PA",
    "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD", "TENNESSEE": "TN",
    "TEXAS": "TX", "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
    "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
}  # fmt: skip

TEXT_COLUMNS: tuple[str, ...] = (
    "permit_number", "well_name", "well_number", "lease_name", "field_name", "operator_name",
    "operator_id", "well_type", "well_type_code", "status", "status_code",
    "orphan_program_status", "well_config", "mineral_lease_type", "mineral_owner_type",
    "federal_mineral_rights", "surface_owner_type",
)  # fmt: skip
DATE_COLUMNS: tuple[str, ...] = (
    "status_date", "permit_date", "spud_date", "completion_date", "plug_date",
    "last_production_date",
)  # fmt: skip
NUMBER_COLUMNS: tuple[str, ...] = ("cum_oil_bbl", "cum_gas_mcf", "cum_water_bbl", "total_depth_ft")
OTHER_COLUMNS: tuple[str, ...] = ("api", "last_production_year", "unconventional")
COLUMNS: frozenset[str] = frozenset((*TEXT_COLUMNS, *DATE_COLUMNS, *NUMBER_COLUMNS,
                                     *OTHER_COLUMNS))  # fmt: skip
REQUIRED: tuple[str, ...] = ("source_id", "state", "title", "publisher", "layers", "uid",
                             "fields", "terms")  # fmt: skip
_MDY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_YMD = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_YMD8 = re.compile(r"(\d{4})(\d{2})(\d{2})")


class WellConfigError(ValueError):
    pass


class WellConfig(dict[str, Any]):
    """One config/wells/*.yaml, checked."""

    @property
    def pii_fields(self) -> tuple[str, ...]:
        """Fields the fixture privacy test checks: pii plus operator_fields."""
        return tuple(dict.fromkeys((*(self.get("pii") or ()),
                                    *(self.get("operator_fields") or ()))))  # fmt: skip


def load_well_config(path: Path) -> WellConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        raise WellConfigError(f"{path.name}: missing {missing}")
    if path.stem != data["source_id"]:
        raise WellConfigError(f"{path.name}: file name must be the source_id")
    unknown = set(data["fields"]) - COLUMNS
    unknown |= set(data.get("regex_fields") or {}) - COLUMNS
    if unknown:
        raise WellConfigError(f"{path.name}: unknown columns {sorted(unknown)}")
    state = str(data["state"])
    if state == "US":
        if not data.get("state_field"):
            raise WellConfigError(f"{path.name}: state US needs state_field")
    elif state not in API_STATE_CODES:
        raise WellConfigError(f"{path.name}: unknown state {state!r}")
    county = data.get("county") or {}
    if len(county) > 1 or set(county) - {"name", "code", "api"}:
        raise WellConfigError(f"{path.name}: county is one of name, code, api")
    lists = set(WELL_ORPHAN_LISTS)
    for layer in data["layers"]:
        if not {"key", "url"} <= set(layer) or layer.get("orphan") not in (None, *lists):
            raise WellConfigError(f"{path.name}: a layer needs key, url; orphan in {lists}")
    values = ((data.get("orphan_values") or {}).get("values") or {}).values()
    if set(values) - lists:
        raise WellConfigError(f"{path.name}: orphan_values map to {sorted(lists)}")
    for d in data.get("null_dates") or ():
        date.fromisoformat(str(d))
    return WellConfig(data)


# --- value readers (pure) --------------------------------------------------------------------


def text(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = " ".join(str(v).split())
    return s or None


def number(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = str(v).strip().replace(",", "")
    try:
        f = float(s)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def a_date(v: Any, null_dates: frozenset[date] = frozenset()) -> date | None:
    """An ArcGIS date (epoch milliseconds, UTC) or a printed date (YYYY-MM-DD, MM/DD/YYYY,
    YYYYMMDD); None for anything else, an impossible date, or one of the null_dates."""
    out: date | None = None
    try:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if not math.isfinite(v):
                return None
            out = datetime.fromtimestamp(v / 1000, tz=UTC).date()
        elif isinstance(v, str):
            s = v.strip()
            if m := _YMD.match(s):
                out = date(int(m[1]), int(m[2]), int(m[3]))
            elif m := _MDY.fullmatch(s):
                out = date(int(m[3]), int(m[1]), int(m[2]))
            elif m := _YMD8.fullmatch(s):
                out = date(int(m[1]), int(m[2]), int(m[3]))
    except (ValueError, OverflowError, OSError):
        return None
    return None if out is None or out in null_dates else out


def boolean(v: Any) -> bool | None:
    s = str(v).strip().upper() if v is not None else ""
    if s in ("Y", "YES", "TRUE", "T", "1"):
        return True
    if s in ("N", "NO", "FALSE", "F", "0"):
        return False
    return None


def api10(raw: Any, state: str, prefix: str | None = None, pad: int | None = None) -> str | None:
    """The 10-digit API number in a published identifier (see the module doc), or None."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, float) and raw.is_integer():
        raw = int(raw)
    digits = re.sub(r"\D", "", str(raw))
    if pad and isinstance(raw, int):
        digits = digits.zfill(pad)
    if len(digits) >= 10:
        out = digits[:10]
    elif len(digits) == 8 and prefix:
        out = prefix + digits
    else:
        return None
    return out if out[:2] == API_STATE_CODES.get(state) else None


def county_of(spec: Mapping[str, Any], attrs: Mapping[str, Any], state: str,
              api: str | None, api_raw: Any = None) -> tuple[str | None, str | None]:  # fmt: skip
    """(county_fips, county_name as published) by the config's county rule."""
    try:
        if "name" in spec:
            name = text(attrs.get(spec["name"]))
            return (county_by_name(state, name).fips5 if name else None), name
        if "code" in spec:
            code = text(attrs.get(spec["code"]))
            return (county_by_fips(state, code).fips5 if code and code.isdigit() else None,
                    None)  # fmt: skip
        if spec.get("api"):
            # the API county code; a bare 3-digit county code where no serial is assigned yet
            # (Texas RRC permitted locations print API '421')
            digits = re.sub(r"\D", "", text(api_raw) or "")
            code = api[2:5] if api else (digits if len(digits) == 3 else None)
            return (county_by_fips(state, code).fips5 if code else None), None
    except KeyError:
        name = text(attrs.get(spec["name"])) if "name" in spec else None
        return None, name
    return None, None


def point(geometry: Any) -> tuple[float, float] | None:
    if not isinstance(geometry, Mapping):
        return None
    x, y = number(geometry.get("x")), number(geometry.get("y"))
    if x is None or y is None or (x == 0 and y == 0):
        return None
    if not (-180 <= x <= 180 and -90 <= y <= 90):
        return None
    return round(x, 7), round(y, 7)


# --- the adapter -----------------------------------------------------------------------------


class WellAdapter(Adapter):
    config: ClassVar[WellConfig]
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "arcgis"
    pii_fields: ClassVar[tuple[str, ...]] = ()

    def __init__(self, client: PoliteClient | None = None) -> None:
        interval = float(self.config.get("min_interval_s", 1.0))
        self.client = client or PoliteClient(min_interval_s=interval, timeout_s=180.0)

    # source row and plan

    def source_row(self) -> Mapping[str, Any]:
        t = self.config["terms"]
        return {
            "source_id": self.source_id,
            "kind": "oil_gas_regulator",
            "jurisdiction": str(self.config["state"]),
            "access_method": "arcgis",
            "base_url": str(self.config["layers"][0]["url"]),
            "terms_url": t.get("url"),
            "terms_summary": " ".join(str(t["summary"]).split()),
            "terms_checked_on": t.get("checked_on"),
            "robots_checked_on": t.get("robots_checked_on"),
            "cost_model": str(t.get("cost_model", "free")),
        }

    @property
    def oid(self) -> str:
        return str(self.config.get("oid_field", "OBJECTID"))

    def layer(self, key: str) -> Mapping[str, Any]:
        for layer in self.config["layers"]:
            if layer["key"] == key:
                return dict(layer)
        raise KeyError(f"{self.source_id}: no layer {key!r}")

    def partitions(self) -> Iterator[dict[str, str]]:
        step = int(self.config.get("window", 25_000))
        for layer in self.config["layers"]:
            body = get_json(self.client, str(layer["url"]) + "/query",
                            {"where": "1=1", "returnIdsOnly": "true", "f": "json"})  # fmt: skip
            ids = sorted(int(i) for i in (body.get("objectIds") or []))
            if not ids:
                raise WellConfigError(f"{self.source_id} {layer['key']}: no object ids: {body}")
            for i in range(0, len(ids), step):
                chunk = ids[i : i + step]
                yield {"layer": str(layer["key"]), "oid_min": str(chunk[0]),
                       "oid_max": str(chunk[-1] + 1)}  # fmt: skip

    def out_fields(self) -> list[str]:
        cfg = self.config
        names = {self.oid, *_list(cfg["uid"]), *cfg["fields"].values()}
        names |= {str(r["field"]) for r in (cfg.get("regex_fields") or {}).values()}
        for key in ("state_field",):
            if cfg.get(key):
                names.add(str(cfg[key]))
        county = cfg.get("county") or {}
        names |= {str(v) for k, v in county.items() if k in ("name", "code")}
        if (cfg.get("api") or {}).get("type_field"):
            names.add(str(cfg["api"]["type_field"]))
        if cfg.get("orphan_values"):
            names.add(str(cfg["orphan_values"]["field"]))
        return sorted(names)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: layer (key), oid_min / oid_max (a half-open object id window, from
        partitions()); limit (one page of that many rows, for fixtures)."""
        p = request.params
        layer = self.layer(p.get("layer") or str(self.config["layers"][0]["key"]))
        url = str(layer["url"])
        meta = get_json(self.client, url, {"f": "json"})
        sr = (meta.get("extent") or {}).get("spatialReference") or meta.get("spatialReference")
        srid = (sr or {}).get("latestWkid") or (sr or {}).get("wkid")
        where = "1=1"
        if "oid_min" in p:
            where = f"{self.oid} >= {int(p['oid_min'])} AND {self.oid} < {int(p['oid_max'])}"
        limit = int(p["limit"]) if p.get("limit") else None
        page = int(self.config.get("page_size", 1000))
        q = ArcGISQuery(url, where, self.out_fields(), (self.oid,), min(limit or page, page),
                        return_geometry=True, geometry_precision=7)  # fmt: skip
        feats, responses = fetch_all(self.client, q, max_pages=1 if limit else 10_000,
                                     sample=bool(limit))  # fmt: skip
        if limit:
            feats = feats[:limit]
        body = {
            "layer": layer["key"], "layer_url": url, "layer_srid": srid, "where": where,
            "features": [{"attributes": f.get("attributes") or {},
                          "geometry": f.get("geometry")} for f in feats],
        }  # fmt: skip
        return Fetched(self.source_id, f"{url}/query?where={where}", responses[-1].retrieved_at,
                       200, canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Well, lease and operator names. Operators are businesses, but many carry a
        founder's personal name ('<NAME> DRILLING CO'), so they are pseudonymized too; the
        pseudonym keeps the entity form (INC, LLC, CO)."""
        from equity.adapters.record import pseudonym  # record imports the registry

        data = json.loads(content)
        pii = set(cls.config.pii_fields)
        for f in data.get("features") or []:
            a = f.get("attributes") or {}
            for k, v in list(a.items()):
                if not isinstance(v, str) or not v.strip():
                    continue
                if k in pii:
                    a[k] = pseudonym(k, v)
        return canonical_json(data)

    # normalize

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        layer = self.layer(str(data["layer"]))
        srid = data.get("layer_srid")
        seen: set[str] = set()
        for f in data.get("features") or []:
            attrs: Mapping[str, Any] = f.get("attributes") or {}
            row = self.row(attrs, f.get("geometry"), layer)
            if row is None:
                continue
            uid = row["well_uid"]
            if uid in seen:  # a second record under one key: keyed by its object id too
                uid = row["well_uid"] = f"{uid}#{attrs.get(self.oid)}"
            if uid in seen:
                continue
            seen.add(uid)
            ctx = RecordContext(fetched, row["county_fips"] or row["state"], uid, "well", f)
            yield ctx.source_record()
            yield ctx.fact(
                "oil_gas_well",
                **row,
                source_srid=int(srid) if row["lon"] is not None and srid else None,
            )

    def row(self, attrs: Mapping[str, Any], geometry: Any,
            layer: Mapping[str, Any]) -> dict[str, Any] | None:  # fmt: skip
        """The oil_gas_well columns of one record (without provenance), or None without a
        key or a known state."""
        cfg = self.config
        key = "-".join(t for t in (text(attrs.get(f)) for f in _list(cfg["uid"])) if t)
        if not key:
            return None
        state = str(cfg["state"])
        if state == "US":
            state = STATE_NAMES.get((text(attrs.get(cfg["state_field"])) or "").upper(), "")
            if not state:
                return None
        fields: Mapping[str, str] = cfg["fields"]
        nulls = frozenset(date.fromisoformat(str(d)) for d in cfg.get("null_dates") or ())
        out: dict[str, Any] = {"well_uid": f"{layer['key']}:{key}",
                               "publisher_layer": str(layer["key"]), "state": state}  # fmt: skip
        rule = cfg.get("api") or {}
        raw_api = attrs.get(fields["api"]) if "api" in fields else None
        if rule.get("type_field") and text(attrs.get(rule["type_field"])) != rule["type_value"]:
            raw_api = None  # the identifier is not an API number (a state permit number)
        out["api_raw"] = text(raw_api)
        out["api10"] = api10(raw_api, state, rule.get("prefix"), rule.get("pad"))
        values: dict[str, Any] = {c: attrs.get(f) for c, f in fields.items() if c != "api"}
        for col, spec in (cfg.get("regex_fields") or {}).items():
            m = re.search(str(spec["pattern"]), str(attrs.get(spec["field"]) or ""))
            values[col] = m.group(1) if m else None
        for col in TEXT_COLUMNS:
            out[col] = text(values.get(col))
        for col in DATE_COLUMNS:
            out[col] = a_date(values.get(col), nulls)
        for col in NUMBER_COLUMNS:
            out[col] = number(values.get(col))
        year = number(values.get("last_production_year"))
        out["last_production_year"] = int(year) if year and 1800 < year < 3000 else None
        out["unconventional"] = boolean(values.get("unconventional"))
        out["county_fips"], out["county_name"] = county_of(cfg.get("county") or {}, attrs,
                                                           state, out["api10"],
                                                           out["api_raw"])  # fmt: skip
        out["orphan_list"] = layer.get("orphan")
        ov = cfg.get("orphan_values") or {}
        if out["orphan_list"] is None and ov:
            out["orphan_list"] = (ov.get("values") or {}).get(text(attrs.get(ov["field"])))
        pt = point(geometry)
        out["lon"], out["lat"] = pt if pt else (None, None)
        out["location_method"] = "service_point" if pt else None
        return out

    def health(self) -> HealthReport:
        layer = self.config["layers"][0]
        meta = get_json(self.client, str(layer["url"]), {"f": "json"})
        names = tuple(sorted(str(f.get("name")) for f in meta.get("fields") or []))
        count = get_json(self.client, str(layer["url"]) + "/query",
                         {"where": "1=1", "returnCountOnly": "true", "f": "json"})  # fmt: skip
        n = int(count.get("count") or 0) if isinstance(count, dict) else 0
        missing = sorted(set(self.out_fields()) - set(names))
        ok = not missing and n > 0
        detail = f"{n} rows" + (f"; missing fields {missing}" if missing else "")
        return HealthReport(self.source_id, ok, datetime.now(UTC), detail, shape=names, rows=n)


def _list(v: Any) -> list[str]:
    return [str(x) for x in v] if isinstance(v, Sequence) and not isinstance(v, str) else [str(v)]


def well_adapter_for(cfg: WellConfig) -> type[WellAdapter]:
    sid = cfg["source_id"]
    return type("Wells_" + sid.replace(".", "_"), (WellAdapter,),
                {"config": cfg, "source_id": sid, "pii_fields": cfg.pii_fields,
                 "__module__": __name__})  # fmt: skip


def all_well_adapters(directory: Path = WELLS_DIR) -> list[type[WellAdapter]]:
    return [well_adapter_for(load_well_config(p)) for p in sorted(directory.glob("*.yaml"))]
