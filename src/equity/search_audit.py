"""Audit the search index against the original lake files it was built from.

The search index (``equity.search_index``) copies columns out of the lake into a few tables so
search need not open thousands of Parquet parts per query. This checks that the copy is
faithful: for each indexed source and table, it re-derives the rows the build *should* have
written — straight from the lake Parquet, with the build's own column expressions and
history filter (``equity.search_index.INDEXED``) — and diffs that against what the index
actually holds, **both ways**:

* ``missing_from_index`` — rows the lake yields that the index does not have (a drop), and
* ``extra_in_index`` — rows the index has that the lake no longer yields (a stale or invented
  row).

The diff is a multiset diff (``EXCEPT ALL``) over the full projected row, so a changed value,
a dropped row, a duplicated row or an extra row all show up. Because it reuses the build's own
mapping, a clean index diffs to zero; any non-zero count is a real discrepancy between the
index and the files. Planting a change in either the lake or the index makes the audit report
it (see the tests), which is how the check itself is checked.

Reads only; writes nothing to the lake or the index. Report counts carry ids and numbers, never
names or addresses.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from equity.search_index import DEFAULT_DB, INDEXED, LAKE, FileSource, _columns, _expr, connect

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    import duckdb


@dataclass(frozen=True)
class TableAudit:
    """The diff for one (source, index table)."""

    source_id: str
    table: str
    lake_rows: int
    index_rows: int
    missing_from_index: int  # in the lake's projection, not in the index
    extra_in_index: int  # in the index, not in the lake's projection

    @property
    def clean(self) -> bool:
        return self.missing_from_index == 0 and self.extra_in_index == 0

    def as_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "table": self.table,
            "lake_rows": self.lake_rows,
            "index_rows": self.index_rows,
            "missing_from_index": self.missing_from_index,
            "extra_in_index": self.extra_in_index,
        }


def _expected_select(con: duckdb.DuckDBPyConnection, files: list[str], table: str) -> str | None:
    """The exact SELECT the build uses to project ``table`` from these lake files, or ``None``
    when the source keeps no rows for it (same skip as :func:`search_index.index_source`)."""
    _lake_table, cols, current = INDEXED[table]
    have = _columns(con, files)
    select = ", ".join(f"{_expr(sql, have)} AS {name}" for name, sql in cols.items())
    if "superseded_at" not in have:
        if not current:
            return None  # this source keeps no history, so the build writes nothing
        where = ""
    else:
        where = f" WHERE superseded_at IS {'' if current else 'NOT '}NULL"
    return f"SELECT {select} FROM read_parquet({_as_list(files)}, union_by_name = true){where}"  # noqa: S608


def _as_list(files: list[str]) -> str:
    return "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in files) + "]"


def audit_table(
    con: duckdb.DuckDBPyConnection, source: FileSource, source_id: str, table: str
) -> TableAudit:
    """Diff one source's rows in one index table against the lake's own projection."""
    lake_table, cols, _current = INDEXED[table]
    col_list = ", ".join(cols)
    files = source.files(source_id, lake_table)
    expected = _expected_select(con, files, table) if files else None
    if expected is None:
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE _expected AS SELECT {col_list} FROM {table} WHERE false"  # noqa: S608
        )
    else:
        con.execute(f"CREATE OR REPLACE TEMP TABLE _expected AS {expected}")
    actual = f"SELECT {col_list} FROM {table} WHERE source_id = '{_q(source_id)}'"  # noqa: S608
    lake_rows = _scalar(con, "SELECT count(*) FROM _expected")
    index_rows = _scalar(con, actual.replace(col_list, "count(*)", 1))
    missing = _scalar(
        con,
        f"SELECT count(*) FROM (SELECT {col_list} FROM _expected "  # noqa: S608
        f"EXCEPT ALL {actual})",
    )
    extra = _scalar(
        con,
        f"SELECT count(*) FROM (({actual}) EXCEPT ALL SELECT {col_list} FROM _expected)",  # noqa: S608
    )
    return TableAudit(source_id, table, lake_rows, index_rows, missing, extra)


def _q(text: str) -> str:
    return text.replace("'", "''")


def _scalar(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = con.execute(sql).fetchone()
    return int(row[0]) if row else 0


def audit_source(
    con: duckdb.DuckDBPyConnection,
    source: FileSource,
    source_id: str,
    tables: Iterable[str] | None = None,
) -> list[TableAudit]:
    """Audit every indexed table (or the named ones) for one source."""
    want = list(tables) if tables is not None else list(INDEXED)
    return [audit_table(con, source, source_id, t) for t in want if t in INDEXED]


def indexed_sources(con: duckdb.DuckDBPyConnection) -> list[str]:
    return [
        r[0] for r in con.execute("SELECT source_id FROM sources ORDER BY source_id").fetchall()
    ]


def run(
    db: Path = DEFAULT_DB,
    lake: Path = LAKE,
    only: Sequence[str] | None = None,
    tables: Sequence[str] | None = None,
) -> dict[str, object]:
    """Audit the index at ``db`` against the lake at ``lake``. ``only`` limits the sources."""
    con = connect(db, read_only=True)
    source = FileSource(lake)
    # Only sources the index actually holds: auditing one it never indexed is meaningless.
    indexed = indexed_sources(con)
    sources = [s for s in indexed if s in set(only)] if only else indexed
    audits: list[TableAudit] = []
    for sid in sources:
        for a in audit_source(con, source, sid, tables):
            if a.lake_rows or a.index_rows:
                audits.append(a)
    dirty = [a for a in audits if not a.clean]
    not_indexed = sorted(set(only) - set(indexed)) if only else []
    return {
        "sources_audited": len(sources),
        "table_audits": len(audits),
        "discrepancies": [a.as_dict() for a in dirty],
        "not_indexed": not_indexed,
        "clean": not dirty,
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit the search index against the lake files.")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--only", nargs="*", help="limit to these source ids")
    ap.add_argument("--tables", nargs="*", help="limit to these index tables")
    ap.add_argument("--report", type=Path, help="write the full JSON report here")
    args = ap.parse_args(argv)
    result = run(args.db, args.lake, args.only, args.tables)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2, sort_keys=True))
    disc = result["discrepancies"]
    assert isinstance(disc, list)
    print(
        f"{result['sources_audited']} sources, {result['table_audits']} table audits, "
        f"{len(disc)} with a discrepancy"
    )
    for d in disc[:40]:
        assert isinstance(d, dict)
        print(
            f"  {d['source_id']} {d['table']}: lake={d['lake_rows']} index={d['index_rows']} "
            f"missing={d['missing_from_index']} extra={d['extra_in_index']}"
        )
    return 1 if disc else 0


if __name__ == "__main__":
    raise SystemExit(main())
