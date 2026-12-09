"""Recheck hosts that were blocked, and court RSS feeds that hold nothing.

    uv run python -m equity.recheck            # probe every host in config/rechecks.yaml
    uv run python -m equity.recheck --feeds    # only list empty court RSS feeds (no network)

A host is probed under the project's robots.txt rule (docs/ops/robots_policy.md) through
PoliteClient: its robots.txt first, then one GET of the probe URL only if robots allows it.
Each host gets one outcome:
  reachable           the probe URL answered 2xx or 3xx
  http_<status>       it answered another status (a 4xx or 5xx page)
  robots_disallowed   robots.txt disallows the probe URL
  robots_unreachable  robots.txt gave 5xx or no connection (the host is disallowed)
  unreachable         no connection to the probe URL (a proxy refusal reads this way too)
Court RSS feeds hold about a day of entries; a feed whose lake folder has no docket entries
after polling (a holiday week, a court that publishes nothing) is listed as empty.

Writes data/health/rechecks/<day>.json (no names) and prints it. Nothing is loaded: a host
that answers is a prompt to add or refresh its source by hand.
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from equity.adapters.http import AccessDenied, PoliteClient
from equity.config import CONFIG_DIR

OUT = Path("data") / "health" / "rechecks"
LAKE = Path("data") / "lake"
BLOCKED = ("proxy", "maintenance", "robots_unreachable")


@dataclass(frozen=True)
class Host:
    id: str
    url: str
    blocked: str
    since: date
    purpose: str


def hosts(config_dir: Path = CONFIG_DIR) -> list[Host]:
    data = yaml.safe_load((config_dir / "rechecks.yaml").read_text())
    out = []
    for h in data["hosts"]:
        if h["blocked"] not in BLOCKED:
            raise ValueError(f"rechecks.yaml: {h['id']}: blocked must be one of {BLOCKED}")
        if not str(h["url"]).startswith("https://"):
            raise ValueError(f"rechecks.yaml: {h['id']}: url must be https")
        out.append(Host(h["id"], h["url"], h["blocked"], h["since"], h["for"]))
    if len({h.id for h in out}) != len(out):
        raise ValueError("rechecks.yaml: duplicate id")
    return out


def probe(client: PoliteClient, url: str) -> str:
    """One host's outcome under the robots rule (see the module doc)."""
    try:
        status = client.get(url).status
    except AccessDenied:
        robots = client._robots_for(url)  # cached: tells a disallow from an unreachable host
        return "robots_unreachable" if getattr(robots, "disallow_all", False) else (
            "robots_disallowed")  # fmt: skip
    except (OSError, http.client.HTTPException):
        return "unreachable"
    return "reachable" if 200 <= status < 400 else f"http_{status}"


def empty_feeds(lake: Path = LAKE) -> list[str]:
    """Court RSS sources (us.*.rss) whose lake folder has no docket entries."""
    out = []
    for d in sorted(lake.glob("us.*.rss")):
        counts = d / "_counts.json"
        n = json.loads(counts.read_text()).get("docket_entry", 0) if counts.exists() else 0
        if not n:
            out.append(d.name)
    return out


def run(client: PoliteClient | None = None, host_list: list[Host] | None = None,
        lake: Path = LAKE, today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        network: bool = True) -> dict[str, Any]:  # fmt: skip
    client = client or PoliteClient()
    result: dict[str, Any] = {"day": today().isoformat(), "hosts": [],
                              "empty_feeds": empty_feeds(lake)}  # fmt: skip
    for h in (host_list if host_list is not None else hosts()) if network else []:
        outcome = probe(client, h.url)
        result["hosts"].append({"id": h.id, "url": h.url, "blocked": h.blocked,
                                "since": h.since.isoformat(), "outcome": outcome,
                                "now_reachable": outcome == "reachable"})  # fmt: skip
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.recheck")
    ap.add_argument("--feeds", action="store_true", help="only list empty RSS feeds")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    result = run(network=not args.feeds)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{result['day']}.json").write_text(json.dumps(result, indent=2))
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
