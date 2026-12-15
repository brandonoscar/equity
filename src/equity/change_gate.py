"""Change gate: one metadata request per layer or dataset says whether a source changed since
its last build, so an unchanged source is not downloaded again (equity.refresh gate).

A source declares what it reads with Adapter.change_targets(): ArcGIS layers and Socrata
datasets whose metadata carries an edit time. The marker read for each one:
  arcgis   editingInfo.dataLastEditDate (the layer's last data edit, epoch ms), or
           editingInfo.lastEditDate (data or schema) where the server gives no data date
  socrata  rowsUpdatedAt from /api/views/<id>.json (the last row change, epoch seconds)
A target with no marker (a MapServer layer without editing info, an error, a robots refusal)
counts as unknown and the source is rebuilt. So is a source with no stored markers yet, and
one whose stored markers were read max_age ago or more (equity.refresh: 28 days), a backstop
for a publisher that replaces data without moving its marker.

Files in the source's lake folder:
  _change_marker.json   the markers its last completed build was made from (synced as state)
  _change_pending.json  markers read before a build that has not finished; equity.refresh
                        finish promotes it to _change_marker.json once the build completes.
Markers are read before the build, so an edit that lands during a build is caught next time.
Deterministic: string equality of published markers, no scoring.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

MARKER = "_change_marker.json"
PENDING = "_change_pending.json"
APIS = ("arcgis", "socrata")

Target = tuple[str, str]  # (api, url): an ArcGIS layer url or a Socrata /api/views/<id>.json
Fetch = Callable[[str, Mapping[str, str]], Any]  # (url, params) -> parsed JSON


@dataclass(frozen=True)
class Decision:
    source_id: str
    build: bool
    reason: str  # changed | unchanged | no_targets | unknown_marker | no_baseline | max_age
    markers: dict[str, str | None]

    def record(self, at: datetime) -> dict[str, Any]:
        return {"at": at.isoformat(timespec="seconds"), "result": self.reason,
                "markers": self.markers}  # fmt: skip


def marker_of(api: str, meta: Any) -> str | None:
    """The edit marker in one metadata document, as text; None when it carries none."""
    if not isinstance(meta, dict) or meta.get("error"):
        return None
    if api == "arcgis":
        info = meta.get("editingInfo")
        if not isinstance(info, dict):
            return None
        value = info.get("dataLastEditDate", info.get("lastEditDate"))
    elif api == "socrata":
        value = meta.get("rowsUpdatedAt")
    else:
        raise ValueError(f"unknown change target api {api!r}")
    if value is None or isinstance(value, bool):
        return None
    return str(value)


def read_markers(targets: tuple[Target, ...], fetch: Fetch) -> dict[str, str | None]:
    """{url: marker} for each target; a failed request reads as None (unknown)."""
    out: dict[str, str | None] = {}
    for api, url in targets:
        params = {"f": "json"} if api == "arcgis" else {}
        try:
            meta = fetch(url, params)
        except Exception:  # any failure means "unknown": the source is rebuilt
            meta = None
        out[url] = marker_of(api, meta)
    return out


def stored(src: Path) -> tuple[dict[str, str | None], datetime | None] | None:
    """The stored markers and when they were read (before the build they describe)."""
    f = src / MARKER
    if not f.exists():
        return None
    record = json.loads(f.read_text())
    markers = record.get("markers")
    if not isinstance(markers, dict):
        return None
    at = record.get("at")
    return dict(markers), datetime.fromisoformat(at) if isinstance(at, str) else None


def decide(
    source_id: str, targets: tuple[Target, ...] | None, src: Path, fetch: Fetch,
    now: datetime | None = None, max_age: timedelta | None = None,
) -> Decision:  # fmt: skip
    """Build or not: build unless every target has a marker, all equal the stored ones, and
    (given now and max_age) the stored ones were read less than max_age ago."""
    if not targets:
        return Decision(source_id, True, "no_targets", {})
    markers = read_markers(targets, fetch)
    if any(v is None for v in markers.values()):
        return Decision(source_id, True, "unknown_marker", markers)
    before = stored(src)
    if before is None:
        return Decision(source_id, True, "no_baseline", markers)
    if before[0] != markers:
        return Decision(source_id, True, "changed", markers)
    read_at = before[1]
    if now is not None and max_age is not None and (read_at is None or now - read_at >= max_age):
        return Decision(source_id, True, "max_age", markers)
    return Decision(source_id, False, "unchanged", markers)


def write_pending(src: Path, decision: Decision, at: datetime) -> None:
    """Keep the markers a build is about to be made from, only when all are known. With an
    unknown marker the stored ones stay: the next check compares with the last build that
    recorded markers, which at worst costs one more build, never a missed change."""
    if decision.markers and all(v is not None for v in decision.markers.values()):
        src.mkdir(parents=True, exist_ok=True)
        (src / PENDING).write_text(json.dumps(decision.record(at), indent=1, sort_keys=True))
    else:
        (src / PENDING).unlink(missing_ok=True)


def promote(src: Path) -> dict[str, Any] | None:
    """After a completed build: its pending markers become the stored ones."""
    pending = src / PENDING
    if not pending.exists():
        return None
    record: dict[str, Any] = json.loads(pending.read_text())
    (src / MARKER).write_text(json.dumps(record, indent=1, sort_keys=True))
    pending.unlink()
    return record


def targets_for(source_id: str) -> tuple[Target, ...] | None:
    from equity.adapters.registry import by_source_id

    try:
        cls = by_source_id(source_id)
    except KeyError:
        return None
    found = cls.change_targets()
    if found is None:
        return None
    for api, _url in found:
        if api not in APIS:
            raise ValueError(f"{source_id}: change target api must be one of {APIS}")
    return found
