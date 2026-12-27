"""ArcGIS REST query paging, shared by every ArcGIS-backed adapter."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from equity.adapters.http import PoliteClient, Response


class ArcGISError(RuntimeError):
    pass


@dataclass(frozen=True)
class ArcGISQuery:
    layer_url: str  # .../MapServer/<n> or .../FeatureServer/<n>
    where: str
    out_fields: Sequence[str]
    order_by: Sequence[str]
    page_size: int
    return_geometry: bool = False
    # Polygon layers on ArcGIS Online / Server 10.x+ FeatureServers: one centroid point per
    # feature ("centroid": {x, y}), without the polygon (returnGeometry stays false).
    return_centroid: bool = False
    # Decimal places of returned coordinates (in outSR degrees); None = the server's own.
    geometry_precision: int | None = None
    # Some servers reject resultOffset/resultRecordCount/orderByFields. Then each query must
    # be a window small enough to come back whole (e.g. an object-id range <= maxRecordCount).
    paginate: bool = True
    # A spatial filter: features meeting this (xmin, ymin, xmax, ymax) box in WGS84 degrees
    # (esriGeometryEnvelope, esriSpatialRelIntersects); None = no spatial filter.
    envelope: tuple[float, float, float, float] | None = None

    def params(self, offset: int) -> dict[str, str]:
        p = {
            "where": self.where,
            "outFields": ",".join(self.out_fields),
            "returnGeometry": "true" if self.return_geometry else "false",
            "outSR": "4326",
            "f": "json",
        }
        if self.envelope is not None:
            p["geometry"] = ",".join(repr(float(v)) for v in self.envelope)
            p["geometryType"] = "esriGeometryEnvelope"
            p["inSR"] = "4326"
            p["spatialRel"] = "esriSpatialRelIntersects"
        if self.return_centroid:
            p["returnCentroid"] = "true"
        if self.geometry_precision is not None and (self.return_geometry or self.return_centroid):
            p["geometryPrecision"] = str(self.geometry_precision)
        if self.paginate:
            p["orderByFields"] = ",".join(self.order_by)
            p["resultOffset"] = str(offset)
            p["resultRecordCount"] = str(self.page_size)
        return p


def parse_page(body: bytes) -> tuple[list[dict[str, Any]], bool]:
    data = json.loads(body)
    if "error" in data:
        raise ArcGISError(str(data["error"]))
    feats = data.get("features")
    if not isinstance(feats, list):
        raise ArcGISError("response has no features list")
    return feats, bool(data.get("exceededTransferLimit"))


TRANSIENT_ERROR_CODES = frozenset({500, 502, 503, 504})


# ArcGIS Online answers some queries under load with this generic 400, and the same query
# succeeds moments later (seen on the Florida cadastral layer at resultOffset 100000,
# 2026-11-16). Specific 400s ("Invalid field ...") are real errors and are not retried.
TRANSIENT_400_PREFIX = "Cannot perform query"
# The same busy answer on some hosted layers: empty message, this in details. The identical
# query succeeds on retry (MassGIS parcels, 2026-11-19).
TRANSIENT_400_DETAIL = "Unable to perform query"


# A hosted layer over its per-minute query quota answers 200 with this code and "Retry after
# 60 sec." (Linn County IA, 2026-12-23), so the wait is that minute, not the short backoff.
QUOTA_ERROR_CODE = 429
QUOTA_WAIT_S = 65.0


def _is_transient(body: bytes) -> bool:
    """An empty or cut-off body, a 5xx error object, or ArcGIS Online's generic busy-400."""
    try:
        data = json.loads(body)
    except ValueError:
        return True
    err = data.get("error") if isinstance(data, dict) else None
    if not isinstance(err, dict):
        return False
    if err.get("code") in TRANSIENT_ERROR_CODES or err.get("code") == QUOTA_ERROR_CODE:
        return True
    if err.get("code") != 400:
        return False
    details = " ".join(str(d) for d in err.get("details") or [])
    return str(err.get("message", "")).startswith(TRANSIENT_400_PREFIX) or (
        not err.get("message") and details.startswith(TRANSIENT_400_DETAIL)
    )


def _retry_wait(client: PoliteClient, body: bytes, attempt: int) -> float:
    """Seconds to wait before asking again: the quota's minute, else the client's backoff."""
    backoff = float(client.backoff_s * 2**attempt)
    try:
        data = json.loads(body)
    except ValueError:
        return backoff
    err = data.get("error") if isinstance(data, dict) else None
    over = isinstance(err, dict) and err.get("code") == QUOTA_ERROR_CODE
    return max(backoff, QUOTA_WAIT_S) if over else backoff


def get_json(client: PoliteClient, url: str, params: Mapping[str, str]) -> Any:
    """One metadata query (counts, id lists, statistics), parsed, retried like a page when the
    answer is transient. A persistent error object is returned for the caller to report."""
    attempt = 0
    while True:
        resp = client.get(url, params)
        if not _is_transient(resp.content) or attempt >= client.retries:
            return json.loads(resp.content)
        client.sleep(_retry_wait(client, resp.content, attempt))
        attempt += 1


def get_page(client: PoliteClient, query: ArcGISQuery, offset: int) -> Response:
    """One query page. A 200 whose body is empty, truncated or a 5xx error object is retried
    with the client's backoff, like an HTTP 5xx; the last response surfaces if it persists."""
    attempt = 0
    while True:
        resp = client.get(query.layer_url + "/query", query.params(offset))
        if resp.status != 200 or not _is_transient(resp.content) or attempt >= client.retries:
            return resp
        client.sleep(_retry_wait(client, resp.content, attempt))
        attempt += 1


def fetch_all(
    client: PoliteClient, query: ArcGISQuery, max_pages: int = 10_000, sample: bool = False
) -> tuple[list[dict[str, Any]], list[Response]]:
    """Page through a query in stable order. Returns features and every raw response.

    sample=True returns after max_pages even if more exist (used to record fixtures).
    """
    features: list[dict[str, Any]] = []
    responses: list[Response] = []
    offset = 0
    for _ in range(max_pages):
        resp = get_page(client, query, offset)
        if resp.status != 200:
            raise ArcGISError(f"HTTP {resp.status} from {resp.url}")
        page, more = parse_page(resp.content)
        features.extend(page)
        responses.append(resp)
        if not query.paginate:
            if more:
                raise ArcGISError("window exceeds the server's record limit; use smaller windows")
            return features, responses
        if not more or not page or (sample and len(responses) >= max_pages):
            return features, responses
        offset += len(page)
    raise ArcGISError(f"stopped after {max_pages} pages; refine the query")
