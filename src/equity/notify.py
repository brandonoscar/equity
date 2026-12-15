"""Push alerts out of equity: counts and refs only, never a name, an address or a label.

    uv run python -m equity.notify listings     # sale lists with rows that appeared or dropped
    uv run python -m equity.notify ping start   # Healthchecks: start / success / fail
    (equity.watch sends its own alert after each watchlist check)

Where alerts go is read from the environment (CI secrets or your shell; never the repo):
  EQUITY_NOTIFY_URL       an ntfy topic URL (https://ntfy.sh/<topic>, or a self-hosted ntfy)
                          or any endpoint that takes a JSON POST (a webhook)
  EQUITY_NOTIFY_FORMAT    ntfy (plain text with a Title header) or json; default ntfy when
                          the URL's host starts with "ntfy", else json
  EQUITY_NOTIFY_TOKEN     optional bearer token (a protected ntfy topic, an authed webhook)
  EQUITY_HEALTHCHECK_URL  a Healthchecks ping URL (https://hc-ping.com/<uuid>, or self-hosted):
                          it alerts you when a scheduled run stops pinging success
With a variable unset nothing is sent. A failed send is reported and never fails the caller.

What leaves the machine, by event:
  sale_listings  source ids, the snapshot day, and listed / appeared / dropped counts
  watch          per changed entry: its position in the watchlist and kind (name, ref,
                 parcel), and the counts of new and gone items; never the entry itself
  ping           the run's state (start, success, fail)
Each send is recorded in the action log (equity.security.log_action), host and counts only.
Deterministic: the alert is a set of counts already computed by equity.refresh and
equity.watch; nothing is scored or labelled.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

SUMMARY = Path("data") / "derived" / "sale_listings" / "summary.json"
PINGS = ("start", "success", "fail")
TIMEOUT_S = 15.0
ATTEMPTS = 3
MAX_LINES = 40  # ntfy messages are capped at 4 KB; the JSON event always carries every source

# (url, body, headers) -> HTTP status
Transport = Callable[[str, bytes, Mapping[str, str]], int]


def urllib_transport(url: str, body: bytes, headers: Mapping[str, str]) -> int:
    req = urllib.request.Request(url, data=body, method="POST", headers=dict(headers))  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310
            return int(resp.status)
    except urllib.error.HTTPError as e:
        return int(e.code)


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or ""


def fmt_for(url: str, env: Mapping[str, str]) -> str:
    fmt = (env.get("EQUITY_NOTIFY_FORMAT") or "").strip().lower()
    if fmt in ("ntfy", "json"):
        return fmt
    if fmt:
        raise ValueError(f"EQUITY_NOTIFY_FORMAT must be ntfy or json, not {fmt!r}")
    return "ntfy" if _host(url).startswith("ntfy") else "json"


def send(
    url: str, body: bytes, headers: Mapping[str, str], transport: Transport = urllib_transport,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:  # fmt: skip
    """POST with up to ATTEMPTS tries (2xx is success; 4xx is not retried)."""
    if not url.startswith(("https://", "http://")):
        raise ValueError("notification URLs must be http(s)")
    for attempt in range(ATTEMPTS):
        try:
            status = transport(url, body, headers)
        except OSError:
            status = 0
        if 200 <= status < 300:
            return True
        if 400 <= status < 500:
            return False
        if attempt + 1 < ATTEMPTS:
            sleep(2.0 * 2**attempt)
    return False


def message(event: dict[str, Any], fmt: str) -> tuple[bytes, dict[str, str]]:
    """The request body and headers for one event in the chosen format."""
    if fmt == "json":
        body = json.dumps(event, sort_keys=True).encode()
        return body, {"Content-Type": "application/json"}
    title, lines = _text(event)
    if len(lines) > MAX_LINES:
        lines = [*lines[:MAX_LINES], f"... and {len(lines) - MAX_LINES} more"]
    return "\n".join(lines).encode(), {"Title": title, "Tags": "equity"}


def _text(event: dict[str, Any]) -> tuple[str, list[str]]:
    if event["event"] == "sale_listings":
        rows = event["sources"]
        title = f"equity: {len(rows)} sale lists changed {event['day']}"
        return title, [f"{r['source_id']}: +{r['appeared']} -{r['dropped']} ({r['listed']} "
                       "listed)" for r in rows]  # fmt: skip
    if event["event"] == "watch":
        title = f"equity: {event['changed']} watchlist entries changed"
        lines = [f"entry {c['entry']} ({c['kind']}): +{c['new']} -{c['gone']}"
                 for c in event["changes"]]  # fmt: skip
        return title, [f"{event['entries']} entries checked {event['at']}", *lines]
    raise ValueError(f"unknown event {event['event']!r}")


def listings_event(summary: Mapping[str, Any], day: date) -> dict[str, Any] | None:
    """Sources whose snapshot of `day` gained or lost listings; None when none did."""
    rows = [
        {"source_id": sid, "listed": int(s["listed"]), "appeared": int(s["appeared"]),
         "dropped": int(s["dropped"])}
        for sid, s in sorted((summary.get("sources") or {}).items())
        if s.get("latest") == day.isoformat() and (s.get("appeared") or s.get("dropped"))
    ]  # fmt: skip
    if not rows:
        return None
    return {"event": "sale_listings", "day": day.isoformat(), "sources": rows,
            "appeared": sum(r["appeared"] for r in rows),
            "dropped": sum(r["dropped"] for r in rows)}  # fmt: skip


def _kind(key: str) -> str:
    kind = key.split(":", 1)[0]
    return kind if kind in ("name", "ref", "parcel") else "other"


def watch_event(results: list[dict[str, Any]], at: datetime) -> dict[str, Any] | None:
    """Counts of new and gone items per changed watchlist entry; None when nothing changed.
    The entry is named by its position (1 = first) and kind, never by its key or label."""
    changes = [
        {"entry": i, "kind": _kind(str(r["key"])), "new": len(r["new"]), "gone": len(r["gone"])}
        for i, r in enumerate(results, start=1) if r["new"] or r["gone"]
    ]  # fmt: skip
    if not changes:
        return None
    return {"event": "watch", "at": at.astimezone(UTC).isoformat(timespec="seconds"),
            "entries": len(results), "changed": len(changes), "changes": changes}  # fmt: skip


def deliver(
    event: dict[str, Any], env: Mapping[str, str], transport: Transport = urllib_transport,
    log: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep,
) -> bool | None:  # fmt: skip
    """Send one event to EQUITY_NOTIFY_URL. None when no URL is set; else whether it went."""
    url = (env.get("EQUITY_NOTIFY_URL") or "").strip()
    if not url:
        return None
    try:
        body, headers = message(event, fmt_for(url, env))
        token = (env.get("EQUITY_NOTIFY_TOKEN") or "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        ok = send(url, body, headers, transport, sleep)
    except ValueError as e:  # a misconfigured variable: reported, never raised
        log(f"notify: not sent: {e}")
        return False
    rows = len(event.get("sources") or event.get("changes") or [])
    _audit(f"notify_{event['event']}", url, rows)
    log(f"notify: {event['event']} ({rows} rows) to {_host(url)}: {'sent' if ok else 'FAILED'}")
    return ok


def ping(
    state: str, env: Mapping[str, str], transport: Transport = urllib_transport,
    log: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep,
) -> bool | None:  # fmt: skip
    """Healthchecks ping: start, success or fail. None when no ping URL is set."""
    if state not in PINGS:
        raise ValueError(f"ping state must be one of {PINGS}")
    base = (env.get("EQUITY_HEALTHCHECK_URL") or "").strip().rstrip("/")
    if not base:
        return None
    url = base if state == "success" else f"{base}/{state}"
    try:
        ok = send(url, b"", {"Content-Type": "text/plain"}, transport, sleep)
    except ValueError as e:
        log(f"health check ping not sent: {e}")
        return False
    log(f"health check ping {state} to {_host(base)}: {'sent' if ok else 'FAILED'}")
    return ok


def _audit(kind: str, url: str, rows: int) -> None:
    from equity.security import log_action

    log_action(kind, Path(_host(url) or "unknown-host"), rows, 0, False, "internal_review")


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.notify", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    li = sub.add_parser("listings", help="sale lists whose latest snapshot gained or lost rows")
    li.add_argument("--summary", type=Path, default=SUMMARY)
    li.add_argument("--day", type=date.fromisoformat, default=None,
                    help="snapshot day to report (default: today, UTC)")  # fmt: skip
    pg = sub.add_parser("ping", help="Healthchecks ping")
    pg.add_argument("state", choices=PINGS)
    args = ap.parse_args(argv)
    env = os.environ if env is None else env
    log: Callable[[str], None] = lambda m: print(m, file=sys.stderr)  # noqa: E731
    if args.cmd == "ping":
        ping(args.state, env, log=log)
        return 0
    if not args.summary.exists():
        log(f"notify: no listing summary at {args.summary}")
        return 0
    day = args.day or datetime.now(UTC).date()
    event = listings_event(json.loads(args.summary.read_text()), day)
    if event is None:
        log(f"notify: no sale list gained or lost rows on {day}")
        return 0
    deliver(event, env, log=log)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
