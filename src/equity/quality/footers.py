"""What a Parquet file says about itself, without reading its rows.

Every file ends in a footer: its columns, and for each one how many values are blank and the
smallest and largest. A footer is a few KB, so what is stored can be checked (which columns, how
full, which dates) at a small part of the billed download of the files themselves.
"""

from __future__ import annotations

import base64
import http.client
import ssl
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import duckdb

from equity.lake_sync import Store

MAGIC = b"PAR1"
TAIL = 8192  # most footers fit in this; a longer one takes a second request
BATCH = 400  # footers summarized at a time
CONNECTIONS = 8  # at once, for one run: other sessions read and write the same bucket

# (key, last n bytes wanted) -> those bytes (the whole file when it is shorter)
Tail = Callable[[str, int], bytes]


class BadFile(ValueError):
    """The bytes are not a whole Parquet file."""


@dataclass(frozen=True)
class Column:
    filled: int  # values that are not NULL (none, when the only text in the file is '')
    low: str | None = None  # dates only, as YYYY-MM-DD
    high: str | None = None


@dataclass(frozen=True)
class Footer:
    rows: int
    columns: Mapping[str, Column]


def spread(items: list[str], n: int) -> list[str]:
    """n of the items, evenly spaced, first and last included."""
    if len(items) <= n:
        return items
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def footer_bytes(key: str, tail: Tail) -> bytes:
    """A Parquet file's footer, as the smallest file that carries it."""
    data = tail(key, TAIL)
    if len(data) < 12 or data[-4:] != MAGIC:
        raise BadFile(f"{key}: not a Parquet file")
    need = int.from_bytes(data[-8:-4], "little") + 8
    if need > len(data):
        data = tail(key, need)
    if need > len(data):
        raise BadFile(f"{key}: footer cut short")
    return MAGIC + data[-need:]


def _summary(paths: list[str]) -> dict[str, Footer]:
    con = duckdb.connect(config={"threads": 1})
    listed = ", ".join("'" + p.replace("'", "''") + "'" for p in paths)
    names: dict[str, dict[str, str]] = {}
    for file, name, kind in con.execute(
        "SELECT file_name, name, converted_type FROM "  # noqa: S608
        f"parquet_schema([{listed}]) WHERE num_children IS NULL"
    ).fetchall():
        names.setdefault(file, {})[name] = kind or ""
    rows = {f: int(n) for f, n in con.execute(
        "SELECT file_name, num_rows FROM "  # noqa: S608
        f"parquet_file_metadata([{listed}])").fetchall()}  # fmt: skip
    found: dict[str, dict[str, Column]] = {f: {} for f in rows}
    for file, col, values, blank, low, high, only_empty in con.execute(
        "SELECT file_name, path_in_schema, sum(num_values), sum(coalesce(stats_null_count, 0)), "  # noqa: S608
        "min(stats_min_value), max(stats_max_value), "
        "coalesce(bool_and(stats_min_value = '' AND stats_max_value = ''), false) "
        f"FROM parquet_metadata([{listed}]) GROUP BY ALL"
    ).fetchall():
        date = names.get(file, {}).get(col) == "DATE"
        found[file][col] = Column(0 if only_empty else int(values - blank),
                                  low if date else None, high if date else None)  # fmt: skip
    con.close()
    # A file with no row group has columns but no statistics.
    return {f: Footer(n, {c: found[f].get(c, Column(0)) for c in names.get(f, {})})
            for f, n in rows.items()}  # fmt: skip


def local(paths: Iterable[Path]) -> dict[Path, Footer]:
    """The footers of files on this machine."""
    files = {p.as_posix(): p for p in paths}
    names = list(files)
    out: dict[Path, Footer] = {}
    for start in range(0, len(names), BATCH):
        out |= {files[n]: f for n, f in _summary(names[start : start + BATCH]).items()}
    return out


def stored(keys: Iterable[str], tail: Tail, workers: int = CONNECTIONS
           ) -> tuple[dict[str, Footer], dict[str, str]]:  # fmt: skip
    """({key: footer}, {key: what is wrong}) of files in storage. A file that is not there or is
    not Parquet is in the second; any other failure is raised."""
    good: dict[str, Footer] = {}
    bad: dict[str, str] = {}
    wanted = list(keys)

    def one(key: str) -> bytes | str:
        try:
            return footer_bytes(key, tail)
        except BadFile as exc:
            return str(exc)
        except FileNotFoundError:
            return f"{key}: not in storage"

    with ThreadPoolExecutor(workers) as pool, tempfile.TemporaryDirectory() as tmp:
        for start in range(0, len(wanted), BATCH):
            batch = wanted[start : start + BATCH]
            named: dict[str, str] = {}
            for i, (key, got) in enumerate(zip(batch, pool.map(one, batch), strict=True)):
                if isinstance(got, str):
                    bad[key] = got
                    continue
                path = Path(tmp) / f"{i}.parquet"
                path.write_bytes(got)
                named[path.as_posix()] = key
            if named:
                good |= {named[p]: f for p, f in _summary(list(named)).items()}
    return good, bad


class StoredTail:
    """Reads the end of files in the lake bucket, one kept-open connection per thread (a new one
    for every small request takes more than twice as long)."""

    def __init__(self, store: Store, sleep: Callable[[float], None] = time.sleep) -> None:
        self.store = store
        self.sleep = sleep
        self.base = urllib.parse.urlsplit(store.base_url)
        self.tls = ssl.create_default_context()
        self.mine = threading.local()

    def _connect(self) -> http.client.HTTPSConnection:
        host = self.base.hostname or ""
        proxy = urllib.request.getproxies().get("https")
        if not proxy or urllib.request.proxy_bypass(host):
            return http.client.HTTPSConnection(host, self.base.port, context=self.tls, timeout=60)
        via = urllib.parse.urlsplit(proxy)
        con = http.client.HTTPSConnection(via.hostname or "", via.port, context=self.tls,
                                          timeout=60)  # fmt: skip
        login = {}
        if via.username:
            user = (
                f"{urllib.parse.unquote(via.username)}:{urllib.parse.unquote(via.password or '')}"
            )
            login["Proxy-Authorization"] = "Basic " + base64.b64encode(user.encode()).decode()
        con.set_tunnel(host, self.base.port or 443, login)
        return con

    def __call__(self, key: str, n: int) -> bytes:
        path = f"{self.base.path}/object/{self.store.bucket}/{urllib.parse.quote(key)}"
        headers = {"Range": f"bytes=-{n}"}
        if self.store.key:
            headers |= {"apikey": self.store.key, "Authorization": f"Bearer {self.store.key}"}
        for attempt in range(self.store.retries + 1):
            try:
                con = getattr(self.mine, "con", None)
                if con is None:
                    con = self.mine.con = self._connect()
                con.request("GET", path, headers=headers)
                resp = con.getresponse()
                body: bytes = resp.read()
                if resp.status in (200, 206):
                    return body[-n:]
                if resp.status == 404 or (resp.status == 400 and b"not_found" in body):
                    raise FileNotFoundError(key)
                raise OSError(f"HTTP {resp.status} for {key}: {body[:200]!r}")
            except FileNotFoundError:
                raise
            except (OSError, http.client.HTTPException) as exc:
                self.mine.con = None
                if attempt == self.store.retries:
                    raise OSError(f"{key}: {exc}") from exc
                self.sleep(2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover
