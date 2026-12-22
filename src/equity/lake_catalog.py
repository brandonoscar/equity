"""A DuckLake catalog over the lake's Parquet parts, where they are: plain SQL on lake tables
without the search-index pull.

    uv run python -m equity.lake_catalog build --tables parcel judgment   # every state
    uv run python -m equity.lake_catalog build --states WV                # every table of WV
    uv run python -m equity.lake_catalog refresh      # add new parts, drop vanished ones
    uv run python -m equity.lake_catalog status       # tables, files, rows, bytes, built_at
    uv run python -m equity.lake_catalog sql "SELECT count(*) FROM parcel WHERE source_id = ?"
    uv run python -m equity.lake_catalog publish      # upload the catalog file to the bucket
    uv run python -m equity.lake_catalog pull         # another machine: download it
    uv run python -m equity.lake_catalog attach       # print the ATTACH snippet

The catalog (data/lake_catalog/lake.ducklake, git-ignored) is a small DuckDB file in the
DuckLake format (DuckDB's MIT `ducklake` extension). It holds metadata only: for each lake
table (party, parcel, judgment, ...; the names equity.schema defines and the search index
reads) the list of Parquet parts in the bucket (lake/<source_id>/<table>/<part>.parquet), each
part's row count, size and column min/max. The parts are registered with
ducklake_add_data_files, never copied: queries read them from the bucket over HTTPS range
requests (DuckDB httpfs), and the min/max let a keyed query skip parts that cannot match.

The lake writer (equity.lake, equity.lake_sync) stays the source of truth; this is a derived
index that `refresh` brings up to date. It is read-oriented: readers attach it READ_ONLY,
and nothing here writes a data file. Never run DuckLake's maintenance on it
(ducklake_expire_snapshots, ducklake_cleanup_old_files, ducklake_merge_adjacent_files,
ducklake_rewrite_data_files): DuckLake treats registered files as its own and those can
delete or rewrite them (the bucket's HTTPS endpoint refuses deletes, but a local lake would
not).

Access: the bucket's object URLs (https://<project>.supabase.co/storage/v1/object/lake/...)
are read like any HTTPS file. In the cloud session the proxy adds the credentials; elsewhere
SUPABASE_SECRET_KEY, when set, is sent as a temporary (never persisted) DuckDB HTTP secret
scoped to the bucket URL.

Schema drift: a table's columns are the schema's (equity.schema) plus any further column a
part has. A part that lacks a column reads it as NULL (allow_missing). A part DuckLake will not
take (a column type it cannot read as the table's) is skipped and listed by `status`.

What it is not: the search index's derived tables (names, name_words, leads,
debtor_owner_candidates, ...) are not here, only the lake's own rows. Lookup and provenance
tables (source, address, fetch_log, ...) repeat across parts, as in equity.lake's views: use
DISTINCT. Fact tables keep every version of a row: filter `superseded_at IS NULL` for the
current ones.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Protocol

import duckdb

from equity import lake_sync

CATALOG = Path("data/lake_catalog/lake.ducklake")
ALIAS = "lake"
META = f"__ducklake_metadata_{ALIAS}"
BUCKET_BASE = f"{lake_sync.DEFAULT_URL}/object/{lake_sync.BUCKET}"
# Where `publish` puts the catalog: the search index export's store (config/index_store.yaml),
# beside its _search_index/, in parts no bigger than the export's (the lake bucket takes 50 MB
# an object).
SHARE_PREFIX = "_lake_catalog"
SHARE_MANIFEST = f"{SHARE_PREFIX}/manifest.json"
PART_BYTES = 40_000_000
# A lake source folder: <state or us>.<place>.<dataset>. Other top folders (_search_index,
# derived, archive, health, test.*) are not sources.
SOURCE_RE = re.compile(r"[a-z]{2}\.[a-z0-9_]+(\.[a-z0-9_]+)*")
TABLE_RE = re.compile(r"[a-z][a-z0-9_]*")
# Parts registered per DuckDB instance and transaction: each part's footer is held in memory
# (parquet metadata cache) between the parallel prefetch and the registration.
CHUNK = 2000
WORKERS = 16

Log = Callable[[str], None]


# ---------------------------------------------------------------------------------------------
# DuckDB set-up


def load_extensions(
    con: duckdb.DuckDBPyConnection, install: bool = True, http: bool = True
) -> None:
    """Load ducklake (MIT) and, for the bucket, httpfs, installing them on first use (INSTALL
    downloads them from DuckDB's extension repository; with install=False a missing one
    raises)."""
    for ext in ("ducklake", "httpfs") if http else ("ducklake",):
        try:
            con.execute(f"LOAD {ext}")
        except duckdb.Error:
            if not install:
                raise
            con.execute(f"INSTALL {ext}")
            con.execute(f"LOAD {ext}")


def _sql_str(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def auth_secret_sql(base: str, key: str | None) -> str | None:
    """A temporary DuckDB HTTP secret that sends the Storage key to the bucket URL only, or
    None without a key (the cloud session's proxy adds it). Never persisted to disk."""
    if not key or not base.startswith("https://"):
        return None
    headers = f"MAP {{'apikey': {_sql_str(key)}, 'Authorization': {_sql_str('Bearer ' + key)}}}"
    return (
        f"CREATE OR REPLACE TEMPORARY SECRET equity_lake_http (TYPE http, "
        f"EXTRA_HTTP_HEADERS {headers}, SCOPE {_sql_str(base)})"
    )


def _instance(base: str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    load_extensions(con, http=base.startswith("https://"))
    # Global, so worker cursors share them: a footer read once (HEAD + range GET) is served
    # from memory to DESCRIBE and ducklake_add_data_files.
    con.execute("SET GLOBAL parquet_metadata_cache = true")
    if base.startswith("https://"):
        con.execute("SET GLOBAL enable_http_metadata_cache = true")
    secret = auth_secret_sql(base, os.environ.get("SUPABASE_SECRET_KEY") or None)
    if secret:
        con.execute(secret)
    return con


def _attach(
    con: duckdb.DuckDBPyConnection, catalog: Path, base: str | None = None, read_only: bool = False
) -> None:
    opts = ["READ_ONLY"] if read_only else []
    if base is not None and not read_only:
        # New writes would go here; nothing here writes data, and HTTPS takes no writes.
        opts.append(f"DATA_PATH {_sql_str(base.rstrip('/') + '/')}")
    tail = f" ({', '.join(opts)})" if opts else ""
    con.execute(f"ATTACH {_sql_str('ducklake:' + catalog.as_posix())} AS {ALIAS}{tail}")


def connect(catalog: Path = CATALOG) -> duckdb.DuckDBPyConnection:
    """A connection with the catalog attached READ_ONLY as `lake` (and USE lake, so plain
    table names work)."""
    if not catalog.exists():
        raise FileNotFoundError(f"no catalog at {catalog}: run `build` or `pull` first")
    base = _meta_from_file(catalog).get("base", BUCKET_BASE)
    con = _instance(base)
    # Several readers may run at once; each DuckDB caches up to 80% of RAM by default.
    con.execute(f"SET memory_limit = '{os.environ.get('EQUITY_DUCKDB_MEMORY', '4GB')}'")
    _attach(con, catalog, read_only=True)
    con.execute(f"USE {ALIAS}")
    return con


def _meta_from_file(catalog: Path) -> dict[str, str]:
    """The catalog's equity_catalog key/values, read straight from the metadata file."""
    con = duckdb.connect(catalog.as_posix(), read_only=True)
    try:
        return _meta(con, _current_db(con))
    finally:
        con.close()


def _current_db(con: duckdb.DuckDBPyConnection) -> str:
    row = con.execute("SELECT current_database()").fetchone()
    return str(row[0]) if row else "main"


# ---------------------------------------------------------------------------------------------
# Bookkeeping beside DuckLake's own tables, in the same metadata file.

BOOKKEEPING = """
CREATE TABLE IF NOT EXISTS {db}.equity_catalog (key VARCHAR PRIMARY KEY, value VARCHAR);
CREATE TABLE IF NOT EXISTS {db}.equity_sources (
    source_id VARCHAR PRIMARY KEY, finished BOOLEAN, counts VARCHAR, listed_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS {db}.equity_skipped (
    table_name VARCHAR, path VARCHAR, reason VARCHAR, skipped_at TIMESTAMPTZ);
"""


def _meta(con: duckdb.DuckDBPyConnection, db: str = META) -> dict[str, str]:
    have = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE database_name = ? AND table_name = ?",
        [db, "equity_catalog"],
    ).fetchone()
    if not have or not have[0]:
        return {}
    rows = con.execute(f"SELECT key, value FROM {db}.equity_catalog").fetchall()  # noqa: S608
    return {str(k): str(v) for k, v in rows}


def _set_meta(con: duckdb.DuckDBPyConnection, values: dict[str, str]) -> None:
    for k, v in values.items():
        con.execute(f"INSERT OR REPLACE INTO {META}.equity_catalog VALUES (?, ?)", [k, v])  # noqa: S608


# ---------------------------------------------------------------------------------------------
# What to register


@dataclass(frozen=True)
class Selection:
    """Tables x states x sources; None means all."""

    tables: tuple[str, ...] | None = None
    states: tuple[str, ...] | None = None
    sources: tuple[str, ...] | None = None

    def wants_source(self, source_id: str) -> bool:
        return (self.sources is None or source_id in self.sources) and (
            self.states is None or source_id.split(".")[0] in self.states
        )

    def wants(self, source_id: str, table: str) -> bool:
        return self.wants_source(source_id) and (self.tables is None or table in self.tables)

    def to_json(self) -> dict[str, list[str] | None]:
        return {
            k: (list(v) if v is not None else None)
            for k, v in (
                ("tables", self.tables),
                ("states", self.states),
                ("sources", self.sources),
            )
        }

    @classmethod
    def make(
        cls,
        tables: Iterable[str] | None = None,
        states: Iterable[str] | None = None,
        sources: Iterable[str] | None = None,
    ) -> Selection:
        def norm(xs: Iterable[str] | None, low: bool = True) -> tuple[str, ...] | None:
            vals = tuple(sorted({x.lower() if low else x for x in xs})) if xs else None
            return vals or None

        return cls(norm(tables), norm(states), norm(sources, low=False))


def _scope(meta: dict[str, str]) -> list[Selection]:
    return [Selection.make(**s) for s in json.loads(meta.get("scope", "[]"))]


def _in_scope(scope: list[Selection], source_id: str, table: str) -> bool:
    return any(s.wants(source_id, table) for s in scope)


# ---------------------------------------------------------------------------------------------
# Listing the lake


class Lister(Protocol):
    base: str

    def sources(self) -> list[str]: ...
    def source_dir(self, source_id: str) -> tuple[dict[str, int], list[str]]: ...
    def files(self, source_id: str, table: str) -> dict[str, int]: ...
    def counts(self, source_id: str) -> dict[str, int] | None: ...


class StoreLister:
    """The lake bucket through equity.lake_sync.Store (Supabase Storage list API)."""

    def __init__(self, store: lake_sync.Store) -> None:
        self.store = store
        self.base = f"{store.base_url}/object/{store.bucket}"

    def sources(self) -> list[str]:
        _, dirs = self.store.list_dir("")
        return sorted(d for d in dirs if SOURCE_RE.fullmatch(d))

    def source_dir(self, source_id: str) -> tuple[dict[str, int], list[str]]:
        return self.store.list_dir(f"{source_id}/")

    def files(self, source_id: str, table: str) -> dict[str, int]:
        found, _ = self.store.list_dir(f"{source_id}/{table}/")
        return {n: s for n, s in found.items() if n.endswith(".parquet")}

    def counts(self, source_id: str) -> dict[str, int] | None:
        try:
            got: dict[str, int] = json.loads(self.store.download(f"{source_id}/_counts.json"))
        except Exception:
            return None
        return got


class DirLister:
    """A local lake folder (data/lake/<source>/<table>/*.parquet): a mirror, or tests."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.base = self.root.as_posix()

    def sources(self) -> list[str]:
        return sorted(
            p.name for p in self.root.iterdir() if p.is_dir() and SOURCE_RE.fullmatch(p.name)
        )

    def source_dir(self, source_id: str) -> tuple[dict[str, int], list[str]]:
        files: dict[str, int] = {}
        dirs: list[str] = []
        for p in sorted((self.root / source_id).iterdir()):
            if p.is_dir():
                dirs.append(p.name)
            else:
                files[p.name] = p.stat().st_size
        return files, dirs

    def files(self, source_id: str, table: str) -> dict[str, int]:
        return {
            p.name: p.stat().st_size
            for p in sorted((self.root / source_id / table).glob("*.parquet"))
        }

    def counts(self, source_id: str) -> dict[str, int] | None:
        path = self.root / source_id / "_counts.json"
        if not path.exists():
            return None
        got: dict[str, int] = json.loads(path.read_text() or "{}")
        return got


def lister_for(base: str) -> Lister:
    if base.startswith("https://"):
        url = base.rsplit("/object/", 1)
        store = lake_sync.Store(
            base_url=url[0],
            bucket=url[1],
            key=os.environ.get("SUPABASE_SECRET_KEY") or None,
            log=lambda _m: None,
        )
        return StoreLister(store)
    return DirLister(Path(base))


@dataclass
class Listed:
    finished: bool
    counts: dict[str, int] | None
    tables: dict[str, dict[str, int]] = field(default_factory=dict)  # table -> {name: size}


def inventory(
    lister: Lister, scope: list[Selection], workers: int = WORKERS, log: Log = print
) -> dict[str, Listed]:
    """Every Parquet part in scope, by source and table, with sizes; and each source's
    finished-build marker and _counts.json (the lake's own row counts)."""
    ids = [s for s in lister.sources() if any(sel.wants_source(s) for sel in scope)]

    def one(source_id: str) -> tuple[str, Listed]:
        top, dirs = lister.source_dir(source_id)
        got = Listed(
            finished="_counts.json" in top,
            counts=lister.counts(source_id) if "_counts.json" in top else None,
        )
        for table in dirs:
            if TABLE_RE.fullmatch(table) and _in_scope(scope, source_id, table):
                parts = lister.files(source_id, table)
                if parts:
                    got.tables[table] = parts
        return source_id, got

    t0 = time.monotonic()
    with ThreadPoolExecutor(workers) as ex:
        out = dict(ex.map(one, ids))
    log(f"listed {len(out)} sources in {time.monotonic() - t0:.0f}s")
    return out


# ---------------------------------------------------------------------------------------------
# Table definitions


@cache
def schema_columns() -> dict[str, tuple[tuple[str, str], ...]]:
    """{table: ((column, DuckDB type), ...)} as equity.schema's migrations define them."""
    from equity.schema.catalog import all_tables
    from equity.schema.clock import system_clock
    from equity.schema.migrate import connect as schema_connect
    from equity.schema.migrate import migrate

    con = schema_connect()
    try:
        migrate(con, system_clock)
        rows = con.execute(
            "SELECT table_name, column_name, data_type FROM duckdb_columns() "
            "WHERE table_name IN (SELECT unnest(?)) ORDER BY table_name, column_index",
            [all_tables()],
        ).fetchall()
    finally:
        con.close()
    out: dict[str, list[tuple[str, str]]] = {}
    for table, col, typ in rows:
        if typ != '"NULL"':
            out.setdefault(str(table), []).append((str(col), str(typ)))
    return {t: tuple(cols) for t, cols in out.items()}


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table_columns(con: duckdb.DuckDBPyConnection, table: str) -> dict[str, str]:
    rows = con.execute(
        "SELECT column_name, data_type FROM duckdb_columns() "
        "WHERE database_name = ? AND schema_name = 'main' AND table_name = ? "
        "ORDER BY column_index",
        [ALIAS, table],
    ).fetchall()
    return {str(c): str(t) for c, t in rows}


def column_types(table: str, parts: Iterable[dict[str, str]]) -> dict[str, str]:
    """One type per column for a table from its parts' footers: the schema's type when some
    part has it (the current writer's), else the type most parts have. Columns keep the
    order they are first seen in."""
    seen: dict[str, Counter[str]] = {}
    for cols in parts:
        for c, t in cols.items():
            seen.setdefault(c, Counter())[t] += 1
    schema = dict(schema_columns().get(table, ()))
    return {
        c: (schema[c] if schema.get(c) in n else n.most_common(1)[0][0]) for c, n in seen.items()
    }


def _ensure_table(
    con: duckdb.DuckDBPyConnection, table: str, file_cols: dict[str, str]
) -> dict[str, str]:
    """Create the DuckLake table (the schema's columns, then columns only parts have) or add
    the columns new parts bring. Returns the table's columns and types."""
    have = _table_columns(con, table)
    if not have:
        cols = dict(schema_columns().get(table, ()))
        cols.update(file_cols)  # schema order first; a part's type where it differs
        if not cols:
            return {}
        body = ", ".join(f"{_ident(c)} {t}" for c, t in cols.items())
        con.execute(f"CREATE TABLE {ALIAS}.{_ident(table)} ({body})")
        return _table_columns(con, table)
    for c in (c for c in file_cols if c not in have):
        con.execute(f"ALTER TABLE {ALIAS}.{_ident(table)} ADD COLUMN {_ident(c)} {file_cols[c]}")
    return _table_columns(con, table)


# ---------------------------------------------------------------------------------------------
# Registration


def registered(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, tuple[int, int]]]:
    """{table: {path: (bytes, rows)}} for the current snapshot."""
    rows = con.execute(f"""
        SELECT t.table_name, f.path, f.file_size_bytes, f.record_count
        FROM {META}.ducklake_data_file f
        JOIN {META}.ducklake_table t ON t.table_id = f.table_id AND t.end_snapshot IS NULL
        WHERE f.end_snapshot IS NULL""").fetchall()  # noqa: S608
    out: dict[str, dict[str, tuple[int, int]]] = {}
    for table, path, size, n in rows:
        out.setdefault(str(table), {})[str(path)] = (int(size or 0), int(n or 0))
    return out


def _prefetch(
    con: duckdb.DuckDBPyConnection, paths: list[str], workers: int
) -> dict[str, dict[str, str] | str]:
    """Read every part's footer in parallel (fills the shared metadata caches). Returns
    {path: {column: type}} or {path: error text} for a part that cannot be read."""

    def one(path: str) -> tuple[str, dict[str, str] | str]:
        cur = con.cursor()
        try:
            cur.execute("SELECT num_rows FROM parquet_file_metadata(?)", [path]).fetchall()
            desc = cur.execute("DESCRIBE SELECT * FROM read_parquet(?)", [path]).fetchall()
            return path, {str(r[0]): str(r[1]) for r in desc}
        except duckdb.Error as exc:
            return path, f"unreadable: {str(exc).splitlines()[0][:300]}"
        finally:
            cur.close()

    with ThreadPoolExecutor(workers) as ex:
        return dict(ex.map(one, paths))


def _add(con: duckdb.DuckDBPyConnection, table: str, paths: list[str]) -> None:
    con.execute(
        f"CALL ducklake_add_data_files({_sql_str(ALIAS)}, {_sql_str(table)}, ?, "
        "allow_missing => true)",
        [paths],
    )


def _register_chunk(
    catalog: Path, base: str, table: str, paths: list[str], workers: int, drop_first: bool
) -> list[tuple[str, str]]:
    """Register one chunk of a table's parts in one transaction (a fresh DuckDB instance, so
    the footer cache never outgrows a chunk). Returns [(path, reason)] skipped."""
    con = _instance(base)
    try:
        _attach(con, catalog, base)
        if drop_first and _table_columns(con, table):
            con.execute(f"DROP TABLE {ALIAS}.{_ident(table)}")
        skipped: list[tuple[str, str]] = []
        good: dict[str, dict[str, str]] = {}
        for p, got in _prefetch(con, paths, workers).items():
            if isinstance(got, str):
                skipped.append((p, got))
            else:
                good[p] = got
        if not good:
            return skipped
        con.execute("BEGIN")
        types = _ensure_table(con, table, column_types(table, good.values()))
        con.execute("COMMIT")
        # Parts whose every column has the table's type go in one call; DuckLake judges the
        # others one by one (it widens INTEGER to BIGINT, say, but refuses VARCHAR for DATE).
        exact = {p for p, cols in good.items() if all(types.get(c) == t for c, t in cols.items())}
        if exact:
            con.execute("BEGIN")
            _add(con, table, sorted(exact))
            con.execute("COMMIT")
        for p in (p for p in good if p not in exact):
            try:
                _add(con, table, [p])
            except duckdb.Error as exc:
                skipped.append((p, str(exc).splitlines()[0][:300]))
        return skipped
    finally:
        con.close()


@dataclass
class SyncReport:
    added: dict[str, int] = field(default_factory=dict)
    removed: dict[str, int] = field(default_factory=dict)
    rebuilt: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str, str]] = field(default_factory=list)
    seconds: float = 0.0


def _split(base: str, path: str) -> tuple[str, str, str] | None:
    """(source_id, table, part name) of a registered path under base."""
    prefix = base.rstrip("/") + "/"
    if not path.startswith(prefix):
        return None
    bits = path[len(prefix) :].split("/")
    return (bits[0], bits[1], bits[2]) if len(bits) == 3 else None


def sync(
    catalog: Path = CATALOG,
    add: Selection | None = None,
    lister: Lister | None = None,
    fresh: bool = False,
    workers: int = WORKERS,
    chunk: int = CHUNK,
    log: Log = print,
) -> SyncReport:
    """Make the catalog hold exactly the in-scope parts the lake has now. `add` widens the
    stored scope first (build); without it the stored scope is refreshed. A table that lost a
    part, or whose part changed size, is registered again whole (DuckLake reads a part to
    retire it, and a vanished part cannot be read)."""
    t0 = time.monotonic()
    if fresh:
        for p in (catalog, catalog.with_name(catalog.name + ".wal")):
            p.unlink(missing_ok=True)
    catalog.parent.mkdir(parents=True, exist_ok=True)
    meta = _meta_from_file(catalog) if catalog.exists() else {}
    base = meta.get("base") or (lister.base if lister else BUCKET_BASE)
    if lister is None:
        lister = lister_for(base)
    if lister.base.rstrip("/") != base.rstrip("/"):
        raise ValueError(f"catalog was built over {base}, not {lister.base}")
    scope = _scope(meta)
    if add is not None and add not in scope:
        scope.append(add)
    if not scope:
        raise ValueError("nothing to register: give --tables, --states or --sources")

    con = _instance(base)
    try:
        _attach(con, catalog, base)
        con.execute(BOOKKEEPING.format(db=META))
        have = registered(con)
        now = datetime.now(UTC)
        if "base" not in meta:
            _set_meta(con, {"base": base, "built_at": now.isoformat()})
        _set_meta(con, {"scope": json.dumps([s.to_json() for s in scope])})
    finally:
        con.close()

    listed = inventory(lister, scope, workers, log)
    want: dict[str, dict[str, int]] = {}
    for sid, got in listed.items():
        for table, parts in got.tables.items():
            for name, size in parts.items():
                want.setdefault(table, {})[f"{base.rstrip('/')}/{sid}/{table}/{name}"] = size

    report = SyncReport()
    for table in sorted(set(want) | set(have)):
        now_parts, had = want.get(table, {}), have.get(table, {})
        gone = [p for p, (size, _n) in had.items() if now_parts.get(p) != size]
        rebuild = bool(gone)
        todo = sorted(now_parts) if rebuild else sorted(p for p in now_parts if p not in had)
        if not todo and not rebuild:
            continue
        if rebuild:
            report.rebuilt.append(table)
            report.removed[table] = len(gone)
        log(f"{table}: {'re-registering' if rebuild else 'adding'} {len(todo)} parts")
        for i in range(0, max(len(todo), 1), chunk):
            part = todo[i : i + chunk]
            for path, why in _register_chunk(
                catalog, base, table, part, workers, drop_first=rebuild and i == 0
            ):
                report.skipped.append((table, path, why))
            log(f"  {table}: {min(i + chunk, len(todo))}/{len(todo)}")
        report.added[table] = len(todo)

    con = _instance(base)
    try:
        _attach(con, catalog, base)
        con.execute(f"DELETE FROM {META}.equity_sources")  # noqa: S608 - all listed again
        for sid, got in listed.items():
            con.execute(
                f"INSERT OR REPLACE INTO {META}.equity_sources VALUES (?, ?, ?, ?)",  # noqa: S608
                [sid, got.finished, json.dumps(got.counts) if got.counts else None, now],
            )
        # Parts skipped before were tried again (they are not registered): keep the new
        # verdicts only, and drop entries for parts no longer in the lake.
        old = con.execute(f"SELECT path FROM {META}.equity_skipped").fetchall()  # noqa: S608
        for (old_path,) in old:
            tbl = (_split(base, str(old_path)) or ("", "", ""))[1]
            if tbl in report.added or str(old_path) not in want.get(tbl, {}):
                con.execute(f"DELETE FROM {META}.equity_skipped WHERE path = ?", [old_path])  # noqa: S608
        for table, path, why in report.skipped:
            con.execute(
                f"INSERT INTO {META}.equity_skipped VALUES (?, ?, ?, ?)",  # noqa: S608
                [table, path, why, now],
            )
        report.seconds = time.monotonic() - t0
        _set_meta(
            con,
            {
                "refreshed_at": datetime.now(UTC).isoformat(),
                "last_sync_seconds": f"{report.seconds:.1f}",
            },
        )
    finally:
        con.close()
    _checkpoint(catalog)
    return report


def _checkpoint(catalog: Path) -> None:
    """Fold the write-ahead log into the catalog file, so it is one file to copy."""
    con = duckdb.connect(catalog.as_posix())
    try:
        con.execute("CHECKPOINT")
    finally:
        con.close()


# ---------------------------------------------------------------------------------------------
# Status and SQL


def status(catalog: Path = CATALOG) -> dict[str, Any]:
    """Tables, files, rows, bytes; when built and refreshed; the scope; the lake's own row
    counts (_counts.json) beside the registered rows; and parts skipped."""
    con = duckdb.connect(catalog.as_posix(), read_only=True)
    try:
        meta = _meta(con, _current_db(con))
        tables = con.execute("""
            SELECT t.table_name, count(f.data_file_id), coalesce(sum(f.record_count), 0),
                   coalesce(sum(f.file_size_bytes), 0)
            FROM ducklake_table t LEFT JOIN ducklake_data_file f
              ON f.table_id = t.table_id AND f.end_snapshot IS NULL
            WHERE t.end_snapshot IS NULL GROUP BY 1 ORDER BY 1""").fetchall()
        paths = con.execute("""
            SELECT t.table_name, f.path, f.record_count, f.file_size_bytes
            FROM ducklake_data_file f JOIN ducklake_table t
              ON t.table_id = f.table_id AND t.end_snapshot IS NULL
            WHERE f.end_snapshot IS NULL ORDER BY 2""").fetchall()
        snaps = con.execute("SELECT count(*), max(snapshot_time) FROM ducklake_snapshot").fetchone()
        spec = con.execute("SELECT value FROM ducklake_metadata WHERE key = 'version'").fetchone()
        sources = con.execute("SELECT source_id, finished, counts FROM equity_sources").fetchall()
        skipped = con.execute(
            "SELECT table_name, path, reason FROM equity_skipped ORDER BY 1, 2"
        ).fetchall()
    finally:
        con.close()
    base = meta.get("base", "")
    fingerprint = hashlib.sha256()
    by_source: dict[tuple[str, str], int] = {}
    for table, path, n, size in paths:
        fingerprint.update(f"{path}\t{size}\n".encode())
        bits = _split(base, str(path))
        if bits:
            key = (bits[0], str(table))
            by_source[key] = by_source.get(key, 0) + int(n or 0)
    # The lake's own counts (each finished source's _counts.json), summed over the sources a
    # table has registered parts from, beside the rows registered for those same sources.
    lake_counts: dict[str, int] = {}
    compared: dict[str, int] = {}
    counts_of = {str(sid): json.loads(c) for sid, _fin, c in sources if c}
    for (sid, table), n in by_source.items():
        if sid in counts_of:
            lake_counts[table] = lake_counts.get(table, 0) + int(counts_of[sid].get(table, 0))
            compared[table] = compared.get(table, 0) + n
    return {
        "catalog": catalog.as_posix(),
        "catalog_bytes": catalog.stat().st_size,
        "base": base,
        "built_at": meta.get("built_at"),
        "refreshed_at": meta.get("refreshed_at"),
        "last_sync_seconds": meta.get("last_sync_seconds"),
        "scope": json.loads(meta.get("scope", "[]")),
        "ducklake_spec": spec[0] if spec else None,
        "duckdb": duckdb.__version__,
        "snapshots": int(snaps[0]) if snaps else 0,
        "last_snapshot": str(snaps[1]) if snaps and snaps[1] else None,
        "lake_version": fingerprint.hexdigest()[:16],
        "sources": len(sources),
        "unfinished_sources": sum(1 for _s, fin, _c in sources if not fin),
        "tables": {
            str(t): {"files": int(f), "rows": int(r), "bytes": int(b)} for t, f, r, b in tables
        },
        "lake_counts": {
            t: {"lake_counts_json": lake_counts[t], "registered": compared[t]}
            for t in sorted(lake_counts)
        },
        "skipped": [{"table": t, "path": p, "reason": r} for t, p, r in skipped],
    }


READ_STATEMENTS = frozenset({duckdb.StatementType.SELECT, duckdb.StatementType.EXPLAIN})


def run_sql(
    query: str, params: list[Any] | None = None, catalog: Path = CATALOG
) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Run one read-only query (SELECT, FROM, WITH, DESCRIBE, SUMMARIZE, SHOW, EXPLAIN) on
    the catalog attached READ_ONLY. Returns (column names, rows)."""
    con = connect(catalog)
    try:
        stmts = con.extract_statements(query)
        if len(stmts) != 1 or stmts[0].type not in READ_STATEMENTS:
            raise ValueError("sql takes one read-only query (SELECT, DESCRIBE, EXPLAIN, ...)")
        cur = con.execute(query, params or [])
        cols = [d[0] for d in cur.description or []]
        return cols, cur.fetchall()
    finally:
        con.close()


ATTACH_SNIPPET = """\
-- DuckDB {duckdb} (the pinned version; the catalog is DuckLake spec 1.1, which older
-- DuckDB releases may not read). The catalog file: data/lake_catalog/lake.ducklake
INSTALL ducklake; INSTALL httpfs;      -- once per machine (downloads the extensions)
LOAD ducklake; LOAD httpfs;
SET GLOBAL parquet_metadata_cache = true; SET GLOBAL enable_http_metadata_cache = true;
ATTACH 'ducklake:data/lake_catalog/lake.ducklake' AS lake (READ_ONLY);
USE lake;
SELECT count(*) FROM parcel WHERE source_id = 'wv.statewide.parcels';
-- Outside the cloud session, send the Storage key (never written to a file):
-- CREATE TEMPORARY SECRET (TYPE http, SCOPE '{base}',
--     EXTRA_HTTP_HEADERS MAP {{'apikey': getenv('SUPABASE_SECRET_KEY'),
--                              'Authorization': 'Bearer ' || getenv('SUPABASE_SECRET_KEY')}});
"""


# ---------------------------------------------------------------------------------------------
# Sharing: the store the search index export goes to (config/index_store.yaml), the same way:
# parts of at most PART_BYTES and a manifest with the whole file's SHA-256.


class ShareStore(Protocol):
    def upload(self, key: str, data: bytes | Path) -> None: ...
    def download(self, key: str) -> bytes: ...


def publish(store: ShareStore, catalog: Path = CATALOG, log: Log = print) -> list[str]:
    """Upload the catalog as parts under _lake_catalog/, then the manifest that names them
    (last, so a reader never sees a manifest whose parts are not all there)."""
    _checkpoint(catalog)
    info = status(catalog)
    data = catalog.read_bytes()
    keys = []
    for i in range(0, max(len(data), 1), PART_BYTES):
        key = f"{SHARE_PREFIX}/lake.ducklake.{i // PART_BYTES:03d}"
        store.upload(key, data[i : i + PART_BYTES])
        keys.append(key)
    keep = ("built_at", "refreshed_at", "lake_version", "tables", "scope", "ducklake_spec")
    manifest = {k: info[k] for k in keep} | {
        "built_with_duckdb": info["duckdb"],
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "parts": keys,
        "published_at": datetime.now(UTC).isoformat(),
    }
    store.upload(SHARE_MANIFEST, json.dumps(manifest, indent=1, sort_keys=True).encode())
    log(f"published {catalog} ({len(data):,} bytes, {len(keys)} parts) to {SHARE_PREFIX}/")
    return keys


def pull(store: ShareStore, catalog: Path = CATALOG, log: Log = print) -> None:
    """Download the published catalog (replacing a local one) and check its SHA-256."""
    manifest = json.loads(store.download(SHARE_MANIFEST))
    data = b"".join(store.download(k) for k in manifest["parts"])
    if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        raise ValueError("pulled catalog does not match the manifest's SHA-256")
    catalog.parent.mkdir(parents=True, exist_ok=True)
    tmp = catalog.with_name(catalog.name + ".tmp")
    tmp.write_bytes(data)
    catalog.with_name(catalog.name + ".wal").unlink(missing_ok=True)
    tmp.replace(catalog)
    log(
        f"pulled {SHARE_PREFIX}/ to {catalog} ({len(data):,} bytes, "
        f"refreshed {manifest.get('refreshed_at')})"
    )


# ---------------------------------------------------------------------------------------------
# CLI


def _print_rows(cols: list[str], rows: list[tuple[Any, ...]], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps([dict(zip(cols, r, strict=True)) for r in rows], default=str, indent=1))
        return
    writer = csv.writer(sys.stdout, delimiter="\t" if fmt == "tsv" else ",")
    writer.writerow(cols)
    writer.writerows(rows)


def _share_store() -> ShareStore:  # pragma: no cover - network
    from equity.r2_store import index_store

    store: ShareStore = index_store()
    return store


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="equity.lake_catalog",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--catalog", type=Path, default=CATALOG)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="register lake tables (widens the catalog's scope)")
    b.add_argument("--tables", nargs="*", help="lake tables (default: all)")
    b.add_argument("--states", nargs="*", help="state codes, e.g. OH WV US (default: all)")
    b.add_argument("--sources", nargs="*", help="source ids (default: all)")
    b.add_argument("--fresh", action="store_true", help="start a new catalog")
    b.add_argument("--lake", type=Path, help="a local lake folder instead of the bucket")
    r = sub.add_parser("refresh", help="add new parts, drop vanished ones, in the stored scope")
    for p in (b, r):
        p.add_argument("--workers", type=int, default=WORKERS)
    st = sub.add_parser("status")
    st.add_argument("--json", action="store_true")
    q = sub.add_parser("sql", help="one read-only query on the catalog")
    q.add_argument("query")
    q.add_argument("params", nargs="*", help="values for ? placeholders")
    q.add_argument("--format", choices=("csv", "tsv", "json"), default="tsv")
    sub.add_parser("publish", help="upload the catalog to the index store (_lake_catalog/)")
    sub.add_parser("pull", help="download the published catalog")
    sub.add_parser("attach", help="print the ATTACH snippet")
    args = ap.parse_args(argv)
    cat: Path = args.catalog
    if args.cmd in ("build", "refresh"):
        sel = None
        lister: Lister | None = None
        if args.cmd == "build":
            if not (args.tables or args.states or args.sources) and not cat.exists():
                ap.error(
                    "build needs --tables, --states or --sources (the whole lake is ~2M "
                    "parts; pick a slice)"
                )
            sel = Selection.make(args.tables, args.states, args.sources)
            lister = DirLister(args.lake) if args.lake else None
        rep = sync(cat, sel, lister, fresh=getattr(args, "fresh", False), workers=args.workers)
        print(
            f"added {sum(rep.added.values())} parts in {len(rep.added)} tables, "
            f"re-registered {rep.rebuilt or 'none'}, skipped {len(rep.skipped)}, "
            f"{rep.seconds:.0f}s"
        )
        for table, path, why in rep.skipped[:20]:
            print(f"skipped {table} {path}: {why}")
        return 0
    if args.cmd == "status":
        info = status(cat)
        if args.json:
            print(json.dumps(info, indent=1, default=str))
            return 0
        print(
            f"catalog {info['catalog']} ({info['catalog_bytes']:,} bytes), DuckLake "
            f"{info['ducklake_spec']}, DuckDB {info['duckdb']}"
        )
        print(f"base {info['base']}")
        print(
            f"built {info['built_at']}, refreshed {info['refreshed_at']} "
            f"({info['last_sync_seconds']}s), lake version {info['lake_version']}, "
            f"{info['snapshots']} snapshots"
        )
        print(f"scope {json.dumps(info['scope'])}")
        print(f"sources {info['sources']} ({info['unfinished_sources']} unfinished)")
        print(f"{'table':<28}{'files':>10}{'rows':>16}{'MB':>12}  lake _counts.json rows")
        for t, v in info["tables"].items():
            lc = info["lake_counts"].get(t)
            cmp = f"  {lc['lake_counts_json']:,} (vs {lc['registered']:,})" if lc else ""
            print(f"{t:<28}{v['files']:>10,}{v['rows']:>16,}{v['bytes'] / 1e6:>12,.1f}{cmp}")
        if info["skipped"]:
            print(f"skipped parts: {len(info['skipped'])}")
            for s in info["skipped"][:20]:
                print(f"  {s['table']} {s['path']}: {s['reason']}")
        return 0
    if args.cmd == "sql":
        cols, rows = run_sql(args.query, args.params, cat)
        _print_rows(cols, rows, args.format)
        return 0
    if args.cmd == "publish":
        publish(_share_store(), cat)
        return 0
    if args.cmd == "pull":
        pull(_share_store(), cat)
        return 0
    base = _meta_from_file(cat).get("base", BUCKET_BASE) if cat.exists() else BUCKET_BASE
    print(ATTACH_SNIPPET.format(duckdb=duckdb.__version__, base=base))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
