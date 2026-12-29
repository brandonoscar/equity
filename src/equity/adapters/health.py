"""Nightly live health check over every registered adapter. Not run in PR CI (no network).

    uv run python -m equity.adapters.health > health.json
    uv run python -m equity.adapters.health --minutes 90 --workers 12 --only <ids...>

Hosts are checked side by side, the sources of one host one after another, so no site is asked
more often than before. Checked one at a time, about 2,900 sources took 5 hours 30 minutes and
twice ran into GitHub's 6-hour limit, which kills the job before it reports anything.

After --minutes no new check starts, and one still running is left behind: those sources are
reported as "not checked", never as up. A run therefore always ends with a report.

A source whose own check has no way to read it (a KeyError in our code, not an answer from the
site) is asked for its page instead: "page answers; rows not checked" when it does.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterable
from typing import Any

from equity.adapters.registry import REGISTRY
from equity.paused import paused

NOT_CHECKED = "not checked"
PAGE_ONLY = "page answers; rows not checked"
MINUTES = 90.0
WORKERS = 12
GRACE_S = 120.0  # what a check already running gets once the time is up


def host_of(cls: Any) -> str:
    """The site a source is read from; the source id when its class does not name one."""
    url = getattr(cls, "layer_url", "") or getattr(cls, "url", "")
    if not url:
        try:
            url = cls().source_row().get("base_url", "")
        except Exception:  # one broken class must not stop the others being checked
            url = ""
    return urllib.parse.urlsplit(str(url)).netloc or str(cls.source_id)


def _page(cls: Any) -> tuple[bool, str]:
    adapter = cls()
    url = str(adapter.source_row().get("base_url", ""))
    status = adapter.client.get(url).status
    return status == 200, PAGE_ONLY if status == 200 else f"HTTP {status} from the source's page"


def check_one(cls: Any) -> dict[str, Any]:
    t0 = time.monotonic()
    out: dict[str, Any] = {"source_id": cls.source_id, "ok": False}
    try:
        report = cls().health()
        out |= {"ok": report.ok, "detail": report.detail, "rows": report.rows,
                "fields": list(report.shape)}  # fmt: skip
    except KeyError as exc:
        try:
            out["ok"], out["detail"] = _page(cls)
        except Exception as second:
            out["detail"] = f"{exc!r}; {second!r}"
    except Exception as exc:
        out["detail"] = repr(exc)
    out["seconds"] = round(time.monotonic() - t0, 1)
    return out


def check_all(
    classes: Iterable[Any], minutes: float = MINUTES, workers: int = WORKERS,
    check: Callable[[Any], dict[str, Any]] = check_one, grace_s: float = GRACE_S,
) -> list[dict[str, Any]]:  # fmt: skip
    """One result per source, in the order given. The hosts with the most sources go first:
    the longest queue decides how long the whole run takes."""
    order = list(classes)
    hosts: dict[str, list[Any]] = {}
    for cls in order:
        hosts.setdefault(host_of(cls), []).append(cls)
    todo: queue.SimpleQueue[list[Any]] = queue.SimpleQueue()
    for group in sorted(hosts.values(), key=len, reverse=True):
        todo.put(group)
    done: dict[str, dict[str, Any]] = {}
    stop_at = time.monotonic() + minutes * 60

    def work() -> None:
        while True:
            try:
                group = todo.get_nowait()
            except queue.Empty:
                return
            for cls in group:
                if time.monotonic() >= stop_at:
                    return
                done[cls.source_id] = check(cls)

    threads = [threading.Thread(target=work, daemon=True) for _ in range(max(1, workers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, stop_at + grace_s - time.monotonic()))
    finished = dict(done)  # a check left running may still write to `done`
    return [finished.get(c.source_id) or {"source_id": c.source_id, "ok": False,
                                          "detail": NOT_CHECKED} for c in order]  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.adapters.health")
    ap.add_argument("--minutes", type=float, default=MINUTES, help="start no check after this")
    ap.add_argument("--workers", type=int, default=WORKERS, help="hosts checked at once")
    ap.add_argument("--only", nargs="*", help="only these source ids")
    args = ap.parse_args([] if argv is None else argv)
    classes = [c for c in REGISTRY if c.source_id not in paused()
               and (not args.only or c.source_id in set(args.only))]  # fmt: skip
    results = check_all(classes, args.minutes, args.workers)
    json.dump({"adapters": len(classes), "results": results}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":  # pragma: no cover
    code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # a check left running in its thread must not hold the job open
