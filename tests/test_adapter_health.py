"""equity.adapters.health: hosts side by side, a time limit that still reports. Offline."""

from __future__ import annotations

import json
import threading
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from equity.adapters import health
from equity.adapters.base import HealthReport

NOW = datetime(2026, 12, 27, tzinfo=UTC)


def _cls(sid: str, host: str, answer: Any = None, page: int = 200) -> Any:
    class Fake:
        source_id = sid
        url = f"https://{host}/x"
        client = SimpleNamespace(get=lambda _u: SimpleNamespace(status=page))

        def source_row(self) -> dict[str, str]:
            return {"base_url": self.url}

        def health(self) -> HealthReport:
            if isinstance(answer, Exception):
                raise answer
            return HealthReport(sid, True, NOW, "ok", ("a",), 5)

    return Fake


def test_one_source_at_a_time_per_host_and_hosts_side_by_side() -> None:
    busy: dict[str, int] = {}
    most = {"host": 0, "all": 0}
    lock = threading.Lock()

    def check(cls: Any) -> dict[str, Any]:
        host = health.host_of(cls)
        with lock:
            busy[host] = busy.get(host, 0) + 1
            most["host"] = max(most["host"], busy[host])
            most["all"] = max(most["all"], sum(busy.values()))
        time.sleep(0.02)
        with lock:
            busy[host] -= 1
        return {"source_id": cls.source_id, "ok": True, "detail": "ok"}

    classes = [_cls(f"zz.{h}.{i}", f"h{h}.example.org") for h in range(4) for i in range(4)]
    out = health.check_all(classes, workers=4, check=check)
    assert [r["source_id"] for r in out] == [c.source_id for c in classes]
    assert most["host"] == 1 and most["all"] > 1


def test_when_time_is_up_the_rest_is_reported_as_not_checked() -> None:
    release = threading.Event()

    def check(cls: Any) -> dict[str, Any]:
        if cls.source_id == "zz.slow":
            release.wait(5)
        return {"source_id": cls.source_id, "ok": True, "detail": "ok"}

    classes = [_cls("zz.slow", "a.example.org"), _cls("zz.after", "a.example.org"),
               _cls("zz.quick", "b.example.org")]  # fmt: skip
    out = {r["source_id"]: r["detail"]
           for r in health.check_all(classes, 0.005, 2, check, grace_s=0.1)}  # fmt: skip
    release.set()
    assert out == {"zz.slow": "not checked", "zz.after": "not checked", "zz.quick": "ok"}


def test_a_check_with_no_way_to_read_the_source_asks_for_its_page() -> None:
    broken = KeyError("portal")
    up = health.check_one(_cls("zz.a", "a.example.org", broken))
    assert up["ok"] and up["detail"] == health.PAGE_ONLY
    gone = health.check_one(_cls("zz.a", "a.example.org", broken, page=404))
    assert not gone["ok"] and "HTTP 404" in gone["detail"]
    no_page = _cls("zz.a", "a.example.org", broken)
    no_page.client = SimpleNamespace(get=lambda _u: 1 / 0)
    assert "portal" in health.check_one(no_page)["detail"]
    down = health.check_one(_cls("zz.b", "b.example.org", OSError("reset")))
    assert not down["ok"] and "reset" in down["detail"]


def test_a_class_without_a_web_address_is_its_own_host() -> None:
    class Bare:
        source_id = "zz.bare"

        def source_row(self) -> dict[str, str]:
            raise RuntimeError("no row")

    assert health.host_of(Bare) == "zz.bare"


def test_main_prints_every_result(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    one = _cls("zz.a", "a.example.org")
    two = _cls("zz.b", "b.example.org", OSError("x"))
    monkeypatch.setattr(health, "REGISTRY", [one, two])
    assert health.main() == 1
    out = json.loads(capsys.readouterr().out)
    assert out["adapters"] == 2 and [r["ok"] for r in out["results"]] == [True, False]
    assert out["results"][0]["rows"] == 5 and out["results"][0]["fields"] == ["a"]
    assert health.main(["--only", "zz.a"]) == 0
