"""Polite HTTP for adapters: robots.txt honored, per-host minimum interval, no auth, a fixed
identifying User-Agent. Standard library only. Transport and clocks are injectable so the
politeness rules are tested offline.
"""

from __future__ import annotations

import gzip
import hashlib
import http.client
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

ROBOTS_RETRY_S = (5.0, 20.0)  # waits before the 2nd and 3rd robots.txt attempts
USER_AGENT = "equity-records/0.1 (public records research; respects robots.txt)"

# (url, headers, timeout) -> (status, body, content_type)
Transport = Callable[[str, Mapping[str, str], float], tuple[int, bytes, str]]
# (url, headers, form body, timeout) -> (status, body, content_type)
PostTransport = Callable[[str, Mapping[str, str], bytes, float], tuple[int, bytes, str]]


class AccessDenied(RuntimeError):
    """robots.txt disallows the URL, or robots.txt was unreachable (RFC 9309: disallow)."""


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    content: bytes
    content_type: str
    retrieved_at: datetime


def decode_body(body: bytes, content_encoding: str | None, partial: bool = False) -> bytes:
    """Undo gzip transfer compression. Stored raw bytes are always the decoded body. `partial`:
    the answer to a Range request may be the first bytes of the compressed file (data.cms.gov
    answers so), which decode to the start of the file; in any other answer a cut is an error."""
    if (content_encoding or "").strip().lower() == "gzip":
        if partial:
            return zlib.decompressobj(wbits=zlib.MAX_WBITS | 16).decompress(body)
        return gzip.decompress(body)
    return body


def urllib_transport(
    url: str, headers: Mapping[str, str], timeout: float
) -> tuple[int, bytes, str]:
    return _urlopen(url, headers, None, timeout)


def urllib_post_transport(
    url: str, headers: Mapping[str, str], body: bytes, timeout: float
) -> tuple[int, bytes, str]:
    # A caller's Content-Type (multipart uploads) wins over the form default.
    hdrs = {"Content-Type": "application/x-www-form-urlencoded", **headers}
    return _urlopen(url, hdrs, body, timeout)


def drop_default_port(url: str) -> str:
    """https://host:443/... -> https://host/... A presigned S3 redirect (Milwaukee open data)
    names :443, but urllib then sends a Host header the signature does not cover."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https" and parts.port == 443 and parts.hostname:
        return urllib.parse.urlunsplit(parts._replace(netloc=parts.hostname))
    return url


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(  # type: ignore[no-untyped-def]
        self, req, fp, code, msg, headers, newurl
    ):
        return super().redirect_request(req, fp, code, msg, headers, drop_default_port(newurl))


_OPENER = urllib.request.build_opener(_Redirects())


def _urlopen(
    url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
) -> tuple[int, bytes, str]:
    # gzip cuts transfer ~10-25x on JSON APIs (Socrata, ArcGIS) at no cost to the server.
    hdrs = {**headers, "Accept-Encoding": "gzip"}
    req = urllib.request.Request(url, data=data, headers=hdrs)  # noqa: S310 - https only
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            body = decode_body(resp.read(), resp.headers.get("Content-Encoding"),
                               partial=resp.status == 206)  # fmt: skip
            return int(resp.status), body, str(resp.headers.get("Content-Type", ""))
    except urllib.error.HTTPError as err:
        body = decode_body(err.read(), err.headers.get("Content-Encoding"))
        return int(err.code), body, str(err.headers.get("Content-Type", ""))


# 520-524: Cloudflare could not reach, or timed out waiting for, the origin server.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504, 520, 521, 522, 523, 524})

# Written permissions inside a robots.txt that let scripts use paths the file disallows for
# crawlers. Honored only while the live robots.txt still contains the quoted sentence
# (compared with comment marks and whitespace removed), and only for the listed prefixes.
SCRIPT_PERMISSIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    # WPRDC (Western Pennsylvania Regional Data Center) robots.txt, read 2026-11-21: "If you
    # use WPRDC data for your scripts or applications, you are allowed to ignore these rules."
    # /api/ is listed "only ... to prevent the heavy activity we see from crawlers". Read again
    # 2026-11-25: "You are welcome to use the CKAN API (/api/) and the DataStore dump
    # downloads (/datastore/dump/) from your own code, notebooks and tools."
    "https://data.wprdc.org": (
        "if you use wprdc data for your scripts or applications, you are allowed to ignore "
        "these rules.",
        ("/api/", "/datastore/dump/"),
    ),
}


def _plain(text: str) -> str:
    return " ".join(text.replace("#", " ").lower().split())


@dataclass
class PoliteClient:
    min_interval_s: float = 1.0
    # Transient failures (dropped connections, 429, 5xx) are retried with exponential
    # backoff: 2, 4, 8 s, then the error (or the last response) surfaces.
    retries: int = 3
    backoff_s: float = 2.0
    timeout_s: float = 60.0
    user_agent: str = USER_AGENT
    transport: Transport = urllib_transport
    post_transport: PostTransport = urllib_post_transport
    sleep: Callable[[float], None] = time.sleep
    monotonic: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    _last: dict[str, float] = field(default_factory=dict)
    _robots: dict[str, urllib.robotparser.RobotFileParser] = field(default_factory=dict)
    _robots_text: dict[str, str] = field(default_factory=dict)

    def _wait_turn(self, host: str, interval_s: float | None = None) -> None:
        gap = self.min_interval_s if interval_s is None else interval_s
        wait = self._last.get(host, float("-inf")) + gap - self.monotonic()
        if wait > 0:
            self.sleep(wait)

    def _robots_for(self, url: str) -> urllib.robotparser.RobotFileParser:
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rp = urllib.robotparser.RobotFileParser(origin + "/robots.txt")
            # A 5xx or network error is retried before the host is treated as unreachable:
            # one dropped connection would otherwise block the host for the whole build
            # (seen 2026-11-25 on PASDA and HRSD, whose robots.txt is a plain 404).
            for backoff in (*ROBOTS_RETRY_S, None):
                self._wait_turn(parts.netloc)
                try:
                    status, body, _ = self.transport(
                        origin + "/robots.txt", {"User-Agent": self.user_agent}, self.timeout_s
                    )
                except OSError:
                    status, body = 599, b""
                self._last[parts.netloc] = self.monotonic()
                if status < 500 or backoff is None:
                    break
                self.sleep(backoff)
            # RFC 9309 (Robots Exclusion Protocol), section 2.3.1:
            #   2xx: obey the file;  4xx "unavailable" (incl. 401/403): no restrictions;
            #   5xx or network error "unreachable": assume complete disallow.
            if 200 <= status < 300:
                # utf-8-sig drops a byte-order mark: robotparser does not, and would then
                # skip a first "User-agent: *" line and with it the whole group (seen
                # 2026-12-17 on a court-records host whose file is "Disallow: /").
                text = body.decode("utf-8-sig", errors="replace")
                rp.parse(text.splitlines())
                self._robots_text[origin] = text
            elif 400 <= status < 500:
                rp.parse([])
            else:
                rp.disallow_all = True  # type: ignore[attr-defined]  # missing from typeshed
            self._robots[origin] = rp
        return self._robots[origin]

    def _script_permitted(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        grant = SCRIPT_PERMISSIONS.get(origin)
        if grant is None or origin not in self._robots_text:
            return False
        sentence, prefixes = grant
        return parts.path.startswith(prefixes) and sentence in _plain(self._robots_text[origin])

    def get(self, url: str, params: Mapping[str, str] | None = None) -> Response:
        full = url + ("?" + urllib.parse.urlencode(sorted(params.items())) if params else "")
        return self._send(full, lambda hdrs: self.transport(full, hdrs, self.timeout_s))

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        """POST a form (e.g. an ASP.NET download button whose only interface is a postback),
        under the same robots.txt, spacing and retry rules as get()."""
        body = urllib.parse.urlencode(list(fields.items())).encode()
        return self._send(url, lambda hdrs: self.post_transport(url, hdrs, body, self.timeout_s))

    def post_bytes(self, url: str, body: bytes, headers: Mapping[str, str]) -> Response:
        """POST a raw body with extra headers (e.g. a JSON page method), under the same
        robots.txt, spacing and retry rules as get()."""
        return self._send(
            url, lambda hdrs: self.post_transport(url, {**hdrs, **headers}, body, self.timeout_s)
        )

    def post_multipart(
        self, url: str, fields: Mapping[str, str], files: Mapping[str, tuple[str, bytes]]
    ) -> Response:
        """POST multipart/form-data: plain fields plus files given as {field: (filename, data)}
        (e.g. the Census batch geocoder's address file), under the same rules as get()."""
        boundary = (
            "equity"
            + hashlib.sha256(
                b"".join(d for _, d in files.values()) + repr(sorted(fields.items())).encode()
            ).hexdigest()[:32]
        )
        parts: list[bytes] = []
        for name, value in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                         f"\r\n\r\n{value}\r\n".encode())  # fmt: skip
        for name, (filename, data) in files.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                         f'filename="{filename}"\r\nContent-Type: application/octet-stream'
                         "\r\n\r\n".encode() + data + b"\r\n")  # fmt: skip
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        ctype = f"multipart/form-data; boundary={boundary}"
        return self._send(
            url,
            lambda hdrs: self.post_transport(
                url, {**hdrs, "Content-Type": ctype}, body, self.timeout_s
            ),
        )

    def _send(
        self, full: str, call: Callable[[Mapping[str, str]], tuple[int, bytes, str]]
    ) -> Response:
        robots = self._robots_for(full)
        if not robots.can_fetch(self.user_agent, full) and not self._script_permitted(full):
            if getattr(robots, "disallow_all", False):  # not a refusal: the site may be down
                raise AccessDenied(f"robots.txt could not be read, so not asked for {full}")
            raise AccessDenied(f"robots.txt disallows {full}")
        host = urllib.parse.urlsplit(full).netloc
        # A robots.txt Crawl-delay longer than our own spacing wins.
        delay = robots.crawl_delay(self.user_agent)
        gap = max(self.min_interval_s, float(delay)) if delay else self.min_interval_s
        attempt = 0
        while True:
            self._wait_turn(host, gap)
            try:
                status, body, ctype = call({"User-Agent": self.user_agent})
            # OSError covers resets, timeouts and RemoteDisconnected; HTTPException covers a
            # body cut off mid-transfer (IncompleteRead), which is not an OSError.
            except (OSError, http.client.HTTPException):
                self._last[host] = self.monotonic()
                if attempt >= self.retries:
                    raise
            else:
                self._last[host] = self.monotonic()
                if status not in RETRY_STATUSES or attempt >= self.retries:
                    return Response(full, status, body, ctype, self.now())
            self.sleep(self.backoff_s * (2**attempt))
            attempt += 1


class RangeClient(PoliteClient):
    """PoliteClient plus GET with a Range header (same robots.txt, spacing and retries)."""

    def get_range(self, url: str, first: int, last: int) -> Response:
        rng = f"bytes={first}-{last}"
        return self._send(url, lambda hdrs: self.transport(url, {**hdrs, "Range": rng},
                                                           self.timeout_s))  # fmt: skip

    def get_tail(self, url: str, n: int) -> Response:
        """The last n bytes (a suffix Range, RFC 9110 14.1.2): where a zip keeps its central
        directory, so a member can be read without knowing the file's size."""
        rng = f"bytes=-{n}"
        return self._send(url, lambda hdrs: self.transport(url, {**hdrs, "Range": rng},
                                                           self.timeout_s))  # fmt: skip


# Past the end of a byte window: enough for the line that straddles it (lines are ~300 bytes).
OVERLAP = 65_536


def window_lines(data: bytes, lo: int, hi: int, start: int, at_eof: bool) -> list[bytes]:
    """The complete lines of `data` (bytes from file offset `start`, at most lo - 1) that begin
    at an offset in [lo, hi). A line that starts before `lo` belongs to the previous window
    (data starts a byte early so a line beginning exactly at lo is seen); the last line is used
    only when it ends in a newline or at the end of the file."""
    pos = 0
    if lo > 0:
        nl = data.find(b"\n", lo - start - 1)
        if nl == -1:
            return []
        pos = nl + 1
    lines: list[bytes] = []
    while pos < len(data) and start + pos < hi:
        nl = data.find(b"\n", pos)
        if nl == -1:
            if at_eof:
                lines.append(data[pos:])
            break
        lines.append(data[pos : nl + 1])
        pos = nl + 1
    return lines
