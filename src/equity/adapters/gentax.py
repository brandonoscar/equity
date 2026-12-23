"""Guest session on a state revenue department's GenTax "TAP" site (Wisconsin's My Tax Account,
Oregon's Revenue Online), read with plain requests and no login.

Every action on these sites is a form post to the same address: the page's script sends the id of
the link pressed with a version token that each answer renews, and the answer is JSON whose `html`
is the redrawn page (the opening page comes in `contents`, as `manager`). Only pages the site
offers to anyone are opened this way.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from equity.adapters.http import PoliteClient, Response
from equity.adapters.tyler_selfservice import SessionTransport

VERSION = re.compile(r"setVerLast\('([^']+)', '([^']*)'")
WINDOW = "FWDC.WND-0000-0000-0000"  # the page names each browser window; any name will do


class PageChanged(RuntimeError):
    """The site did not answer the way it did when the adapter was written."""


@dataclass
class GuestSession:
    """One guest session: `begin` opens it, `event` presses a link."""

    start: str
    base: str
    min_interval_s: float = 1.0
    timeout_s: float = 180.0
    transport: SessionTransport = field(default_factory=SessionTransport)
    client: PoliteClient | None = None
    version: str = ""
    source: str = ""
    calls: int = 0

    @property
    def http(self) -> PoliteClient:
        if self.client is None:
            self.client = PoliteClient(
                min_interval_s=self.min_interval_s, timeout_s=self.timeout_s,
                transport=self.transport.get, post_transport=self.transport.post)  # fmt: skip
        return self.client

    def _tracking(self) -> dict[str, str]:
        """The fields the page's own script adds to each request."""
        self.calls += 1
        now = int(self.http.now().timestamp() * 1000)
        return {"LASTFOCUSFIELD__": "", "FAST_SCRIPT_VER__": "1", "FAST_VERLAST__": self.version,
                "FAST_VERLAST_SOURCE__": self.source, "FAST_CLIENT_WHEN__": str(now),
                "FAST_CLIENT_WINDOW__": WINDOW, "FAST_CLIENT_AJAX_ID__": str(self.calls),
                "FAST_CLIENT_TRIGGER__": "", "FAST_CLIENT_SOURCE_ID__": ""}  # fmt: skip

    def _read(self, resp: Response) -> dict[str, Any]:
        where = resp.url.split("?")[0]
        if resp.status != 200:
            raise PageChanged(f"{where}: HTTP {resp.status}")
        headers = self.transport.last_headers
        if headers.get("fast-ver-last"):
            self.version = headers["fast-ver-last"]
            self.source = headers.get("fast-ver-source") or "fwdcAjaxSuccessHeader"
        try:
            body = json.loads(resp.content)
        except ValueError as exc:
            raise PageChanged(f"{where}: not the site's JSON") from exc
        return body if isinstance(body, dict) else {}

    def begin(self) -> str:
        """Open the site and return its first page."""
        first = self.http.get(self.start)
        found = VERSION.search(first.content.decode("utf-8", "replace"))
        if first.status != 200 or found is None:
            raise PageChanged(f"{self.start}: HTTP {first.status}, no session")
        self.version, self.source = found[1], found[2]
        answer = self._read(self.http.get(self.base, {"Load": "1", **self._tracking()}))
        parts = [answer, *(c for c in answer.get("contents") or [] if isinstance(c, dict))]
        return "".join(str(p.get("html") or p.get("manager") or "") for p in parts)

    def post(self, action: str, form: dict[str, str]) -> dict[str, Any]:
        return self._read(
            self.http.post_form(
                f"{self.base}{action}", {**form, "DOC_MODAL_ID__": "0", **self._tracking()}
            )
        )

    def event(self, link: str, form: dict[str, str] | None = None) -> dict[str, Any]:
        return self.post("EventOccurred", {**(form or {}), "EVENT__": link, "TYPE__": "0",
                                           "CLOSECONFIRMED__": "false"})  # fmt: skip
