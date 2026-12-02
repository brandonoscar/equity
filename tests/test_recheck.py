"""Blocked-host rechecks: each outcome under the robots rule, and empty feeds. Offline."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from equity import recheck
from equity.adapters.http import PoliteClient


def _client(routes: Mapping[str, tuple[int, bytes]]) -> PoliteClient:
    def net(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        for prefix, (status, body) in routes.items():
            if url.startswith(prefix):
                return status, body, "text/plain"
        raise OSError("unreachable")

    return PoliteClient(transport=net, sleep=lambda s: None, monotonic=lambda: 0.0,
                        now=lambda: datetime(2026, 12, 1, tzinfo=UTC), retries=0)  # fmt: skip


@pytest.mark.parametrize(("routes", "outcome"), [
    ({"https://a.test/robots.txt": (404, b""), "https://a.test/": (200, b"ok")}, "reachable"),
    ({"https://a.test/robots.txt": (403, b""), "https://a.test/": (503, b"")}, "http_503"),
    ({"https://a.test/robots.txt": (200, b"User-agent: *\nDisallow: /\n")}, "robots_disallowed"),
    ({"https://a.test/robots.txt": (500, b"")}, "robots_unreachable"),
    ({}, "robots_unreachable"),
    ({"https://a.test/robots.txt": (404, b"")}, "unreachable"),
])  # fmt: skip
def test_probe_outcomes(routes: Mapping[str, tuple[int, bytes]], outcome: str) -> None:
    assert recheck.probe(_client(routes), "https://a.test/page") == outcome


def test_run_reports_hosts_and_empty_feeds(tmp_path: Path) -> None:
    for name, entries in (("us.aaa.rss", 0), ("us.bbb.rss", 5), ("us.ccc.rss", None)):
        d = tmp_path / name
        d.mkdir()
        if entries is not None:
            (d / "_counts.json").write_text(json.dumps({"docket_entry": entries}))
    host = recheck.Host("x.test", "https://a.test/", "proxy", date(2026, 12, 1), "a list")
    client = _client({"https://a.test/robots.txt": (404, b""), "https://a.test/": (200, b"")})
    out = recheck.run(client, [host], tmp_path, today=lambda: date(2026, 12, 2))
    assert out["empty_feeds"] == ["us.aaa.rss", "us.ccc.rss"]
    assert out["hosts"] == [{"id": "x.test", "url": "https://a.test/", "blocked": "proxy",
                             "since": "2026-12-01", "outcome": "reachable",
                             "now_reachable": True}]  # fmt: skip
    assert recheck.run(client, [host], tmp_path, network=False)["hosts"] == []


def test_shipped_host_list_is_well_formed(tmp_path: Path) -> None:
    listed = recheck.hosts()
    assert {h.blocked for h in listed} <= set(recheck.BLOCKED) and listed
    (tmp_path / "rechecks.yaml").write_text(
        "hosts:\n  - {id: a, url: 'http://a.test/', blocked: proxy, since: 2026-12-01, for: x}\n"
    )
    with pytest.raises(ValueError, match="https"):
        recheck.hosts(tmp_path)
