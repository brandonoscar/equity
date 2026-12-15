"""Push alerts: counts and refs only, sent where the environment says, never fatal."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import notify, watch

DAY = date(2026, 12, 14)
AT = datetime(2026, 12, 14, 18, 30, tzinfo=UTC)
NTFY = "https://ntfy.example.test/equity-alerts"
HOOK = "https://hooks.example.test/in"
SUMMARY = {"snapshots": 9, "sources": {
    "wi.milwaukee.foreclosure_sales": {"latest": "2026-12-14", "listed": 400, "appeared": 3,
                                       "dropped": 1},
    "oh.lucas.land_bank": {"latest": "2026-12-14", "listed": 50, "appeared": 0, "dropped": 0},
    "us.hud.fha_reo": {"latest": "2026-12-13", "listed": 900, "appeared": 7, "dropped": 2},
}}  # fmt: skip


class Recorder:
    def __init__(self, statuses: list[int | Exception] | None = None) -> None:
        self.statuses = list(statuses or [200])
        self.calls: list[tuple[str, bytes, dict[str, str]]] = []

    def __call__(self, url: str, body: bytes, headers: Mapping[str, str]) -> int:
        self.calls.append((url, body, dict(headers)))
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        if isinstance(status, Exception):
            raise status
        return status


def _no_sleep(_s: float) -> None:
    return None


def test_listings_event_reports_only_the_days_changed_lists() -> None:
    event = notify.listings_event(SUMMARY, DAY)
    assert event == {"event": "sale_listings", "day": "2026-12-14", "appeared": 3, "dropped": 1,
                     "sources": [{"source_id": "wi.milwaukee.foreclosure_sales", "listed": 400,
                                  "appeared": 3, "dropped": 1}]}  # fmt: skip
    assert notify.listings_event(SUMMARY, date(2026, 12, 15)) is None
    assert notify.listings_event({}, DAY) is None


def test_watch_event_never_carries_the_entry_or_its_label() -> None:
    results = [
        {"key": "name:OH:A PRIVATE NAME", "label": "a label", "new": ["doc"], "gone": []},
        {"key": "parcel:39049-1", "label": "", "new": [], "gone": []},
        {"key": "ref:x.y:p1", "label": "", "new": ["a", "b"], "gone": ["c"]},
        {"key": "odd", "label": "", "new": [], "gone": ["z"]},
    ]
    event = notify.watch_event(results, AT)
    assert event == {"event": "watch", "at": "2026-12-14T18:30:00+00:00", "entries": 4,
                     "changed": 3, "changes": [
                         {"entry": 1, "kind": "name", "new": 1, "gone": 0},
                         {"entry": 3, "kind": "ref", "new": 2, "gone": 1},
                         {"entry": 4, "kind": "other", "new": 0, "gone": 1}]}  # fmt: skip
    text = json.dumps(event) + notify.message(event, "ntfy")[0].decode()
    assert "PRIVATE" not in text and "label" not in text
    assert notify.watch_event(results[1:2], AT) is None


def test_message_formats() -> None:
    event = notify.listings_event(SUMMARY, DAY)
    assert event is not None
    body, headers = notify.message(event, "json")
    assert json.loads(body) == event
    assert headers == {"Content-Type": "application/json"}
    body, headers = notify.message(event, "ntfy")
    assert body == b"wi.milwaukee.foreclosure_sales: +3 -1 (400 listed)"
    assert headers == {"Title": "equity: 1 sale lists changed 2026-12-14", "Tags": "equity"}
    many = {**event, "sources": [{"source_id": f"s{i}", "listed": 1, "appeared": 1,
                                  "dropped": 0} for i in range(notify.MAX_LINES + 5)]}  # fmt: skip
    lines = notify.message(many, "ntfy")[0].decode().splitlines()
    assert len(lines) == notify.MAX_LINES + 1
    assert lines[-1] == "... and 5 more"
    with pytest.raises(ValueError, match="unknown event"):
        notify.message({"event": "other"}, "ntfy")


def test_format_follows_the_variable_or_the_host() -> None:
    assert notify.fmt_for(NTFY, {}) == "ntfy"
    assert notify.fmt_for(HOOK, {}) == "json"
    assert notify.fmt_for(NTFY, {"EQUITY_NOTIFY_FORMAT": " JSON "}) == "json"
    with pytest.raises(ValueError, match="ntfy or json"):
        notify.fmt_for(HOOK, {"EQUITY_NOTIFY_FORMAT": "slack"})


def test_send_retries_server_errors_but_not_client_errors() -> None:
    t = Recorder([503, OSError("reset"), 200])
    assert notify.send(HOOK, b"x", {}, t, _no_sleep) is True
    assert len(t.calls) == 3
    t = Recorder([404])
    assert notify.send(HOOK, b"x", {}, t, _no_sleep) is False
    assert len(t.calls) == 1
    t = Recorder([500])
    assert notify.send(HOOK, b"x", {}, t, _no_sleep) is False
    assert len(t.calls) == notify.ATTEMPTS
    with pytest.raises(ValueError, match="http"):
        notify.send("file:///etc/passwd", b"", {}, t, _no_sleep)


def test_deliver_sends_to_the_configured_url_and_logs_counts_only(tmp_path: Path) -> None:
    import equity.security

    event = notify.listings_event(SUMMARY, DAY)
    assert event is not None
    logs: list[str] = []
    t = Recorder()
    assert notify.deliver(event, {}, t, logs.append) is None  # no URL: nothing sent
    assert t.calls == []
    env = {"EQUITY_NOTIFY_URL": NTFY, "EQUITY_NOTIFY_TOKEN": "tok"}
    assert notify.deliver(event, env, t, logs.append, _no_sleep) is True
    url, _body, headers = t.calls[0]
    assert url == NTFY
    assert headers["Authorization"] == "Bearer tok"
    assert logs == ["notify: sale_listings (1 rows) to ntfy.example.test: sent"]
    audit = [json.loads(x) for x in equity.security.ACTION_LOG.read_text().splitlines()]
    assert audit[-1]["kind"] == "notify_sale_listings"
    assert audit[-1]["file"] == "ntfy.example.test"
    assert audit[-1]["rows"] == 1
    bad = {"EQUITY_NOTIFY_URL": HOOK, "EQUITY_NOTIFY_FORMAT": "xml"}
    assert notify.deliver(event, bad, t, logs.append, _no_sleep) is False
    assert logs[-1].startswith("notify: not sent: ")


def test_ping_urls() -> None:
    t = Recorder()
    env = {"EQUITY_HEALTHCHECK_URL": "https://hc.example.test/ping/uuid/"}
    logs: list[str] = []
    assert notify.ping("start", {}, t, logs.append) is None
    for state in notify.PINGS:
        assert notify.ping(state, env, t, logs.append, _no_sleep) is True
    assert [c[0] for c in t.calls] == ["https://hc.example.test/ping/uuid/start",
                                       "https://hc.example.test/ping/uuid",
                                       "https://hc.example.test/ping/uuid/fail"]  # fmt: skip
    assert notify.ping("fail", {"EQUITY_HEALTHCHECK_URL": "ftp://x"}, t, logs.append) is False
    with pytest.raises(ValueError, match="ping state"):
        notify.ping("done", env, t)


def test_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, Mapping[str, str]]] = []

    def deliver(event: dict[str, Any], env: Mapping[str, str], **_: Any) -> bool:
        sent.append((event["event"], env))
        return True

    pinged: list[str] = []
    monkeypatch.setattr(notify, "deliver", deliver)
    monkeypatch.setattr(notify, "ping", lambda state, env, **_: pinged.append(state))
    summary = tmp_path / "summary.json"
    env = {"EQUITY_NOTIFY_URL": HOOK}
    assert notify.main(["listings", "--summary", str(summary)], env) == 0  # no summary
    summary.write_text(json.dumps(SUMMARY))
    assert notify.main(["listings", "--summary", str(summary), "--day", "2026-12-15"], env) == 0
    assert sent == []
    assert notify.main(["listings", "--summary", str(summary), "--day", "2026-12-14"], env) == 0
    assert sent == [("sale_listings", env)]
    assert notify.main(["ping", "start"], env) == 0
    assert pinged == ["start"]


def test_urllib_transport_returns_the_status(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error
    import urllib.request

    class Resp:
        status = 201

        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

    requests: list[urllib.request.Request] = []

    def ok(req: urllib.request.Request, timeout: float) -> Resp:
        requests.append(req)
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", ok)
    assert notify.urllib_transport(HOOK, b"{}", {"Content-Type": "application/json"}) == 201
    assert requests[0].get_method() == "POST"

    def refused(req: urllib.request.Request, timeout: float) -> Resp:
        raise urllib.error.HTTPError(HOOK, 403, "Forbidden", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", refused)
    assert notify.urllib_transport(HOOK, b"{}", {}) == 403


def test_watch_pushes_a_counts_only_alert_when_entries_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = [{"key": "name:OH:A PRIVATE NAME", "label": "", "baseline": False,
                "new": ["doc"], "gone": [], "note": "", "items": 1}]  # fmt: skip
    monkeypatch.setattr(watch, "check", lambda con, entries, state: results)
    sent: list[tuple[dict[str, Any], Mapping[str, str]]] = []
    monkeypatch.setattr(notify, "deliver",
                        lambda event, env, **_: sent.append((event, env)))  # fmt: skip
    wl = tmp_path / "watchlist.yaml"
    wl.write_text("- name: A PRIVATE NAME\n  state: OH\n")
    env = {"EQUITY_NOTIFY_URL": HOOK}
    con = duckdb.connect()
    assert watch.run(tmp_path / "x.duckdb", wl, tmp_path, log=lambda m: None, con=con,
                     env=env) == results  # fmt: skip
    assert [(e["event"], e["changes"]) for e, _ in sent] == [
        ("watch", [{"entry": 1, "kind": "name", "new": 1, "gone": 0}])]  # fmt: skip
    results[0]["new"] = []
    watch.run(tmp_path / "x.duckdb", wl, tmp_path, log=lambda m: None, con=con, env=env)
    assert len(sent) == 1  # nothing changed: nothing sent
