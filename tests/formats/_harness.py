"""Shared harness for the format tests: write a minimal config, drive the real reader over a
sample body, and read back the facts by kind. No network, no stored download -- the rows are
hand-built in each test so the expected debtor/creditor/date/amount/parcel are known exactly."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from equity.adapters.base import Fetched
from equity.adapters.deeds import deed_adapter_for, load_deed_config
from equity.adapters.liens import lien_adapter_for, load_lien_config

AT = datetime(2026, 12, 11, tzinfo=UTC)


def write_cfg(tmp_path: Path, base: dict[str, Any], **over: Any) -> Path:
    """Write ``base`` (with ``over`` applied) as the config YAML the reader loads."""
    data: dict[str, Any] = dict(base)
    data.update(over)
    path = tmp_path / "z.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def _facts(cls: Any, rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    body = json.dumps({"rows": rows}).encode()
    fetched = Fetched(cls.source_id, "x", AT, 200, body, "")
    return [(r.table, dict(r.row)) for r in cls().normalize(fetched)]


def lien_facts(cfg: Path, rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    return _facts(lien_adapter_for(load_lien_config(cfg)), rows)


def deed_facts(cfg: Path, rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    return _facts(deed_adapter_for(load_deed_config(cfg)), rows)


def parties_by_role(out: list[tuple[str, dict[str, Any]]]) -> dict[str, list[str]]:
    """{role -> sorted raw names}: who the reader put on each side of the instrument."""
    name_of = {r["party_id"]: r["raw_name"] for t, r in out if t == "party"}
    roles: dict[str, list[str]] = {}
    for t, r in out:
        if t == "instrument_party":
            roles.setdefault(str(r["role"]), []).append(str(name_of[r["party_id"]]))
    return {k: sorted(v) for k, v in roles.items()}


def instruments(out: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    return [r for t, r in out if t == "instrument"]


def parcel_uids(out: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [str(r["parcel_uid"]) for t, r in out if t == "instrument_parcel"]
