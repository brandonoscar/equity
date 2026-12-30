"""Craven County (NC) parcels: every partition is one page the server answers in time. Offline."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping

from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id

# As scattered as the layer's: a thin first stretch, then dense (60,056 ids in 660,885).
IDS = [*range(357_496, 893_000, 270), *range(893_035, 1_018_381, 2)][:60_056]


def _server(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
    """The layer's query page; a page past the first rows of a wide window takes over 60 s
    (measured 2026-12-28), which the client gives up on."""
    if url.endswith("/robots.txt"):
        return 404, b"", "text/plain"
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    if "outStatistics" in q:
        body: dict[str, object] = {"features": [{"attributes": {"lo": IDS[0], "hi": IDS[-1]}}]}
    elif "returnCountOnly" in q:
        body = {"count": len(IDS)}
    elif "returnIdsOnly" in q:
        body = {"objectIdFieldName": "OBJECTID", "objectIds": IDS}
    else:
        lo, hi = (int(c.split("=")[-1].split("<")[-1]) for c in q["where"].split(" AND "))
        found = [i for i in IDS if lo <= i < hi]
        at, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        if len(found) > n and 2_000 <= at + n <= 4_000:
            raise TimeoutError("The read operation timed out")
        rows = [{"attributes": {"OBJECTID": i, "PID": f"T-{i}"}} for i in found[at : at + n]]
        body = {"features": rows, "exceededTransferLimit": len(found) > at + n}
    return 200, json.dumps(body).encode(), "application/json"


def test_each_partition_is_one_page_and_no_row_is_left_out() -> None:
    client = PoliteClient(transport=_server, sleep=lambda s: None)
    adapter = by_source_id("nc.craven.parcels")(client)  # type: ignore[call-arg]
    plan = list(adapter.partitions())
    first = json.loads(adapter.fetch(FetchRequest(plan[0])).content)["attributes"]
    assert 0 < len(first) <= 1_000
    windows = [(int(p["oid_min"]), int(p["oid_max"])) for p in plan]
    assert all(sum(lo <= i < hi for i in IDS) <= 1_000 for lo, hi in windows)
    assert [i for lo, hi in windows for i in IDS if lo <= i < hi] == IDS
