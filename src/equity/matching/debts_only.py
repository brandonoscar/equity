"""A copy of the lake in which some sources hold only their debts.

A clerk's index holds every recorded document: Duval County FL has 10.5 million, 1.9 million of
them judgments or tax warrants. The match reads a debtor source's parties again and again, and
six such indexes ran Florida out of memory. trimmed_lake gives the run a folder where each named
source has only:

- the instruments whose doc_type is one of its debt types,
- the instruments that refer to one of those (a release, an assignment),
- their parties, parcels, references and other per-instrument rows.

Everything else (other sources, tables with no instrument in them) is a link to the real lake,
which is never written to.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import duckdb


def _files(folder: Path) -> str:
    return "'" + str(folder / "*.parquet").replace("'", "''") + "'"


def _trim(source: Path, types: list[str], out: Path) -> None:
    out.mkdir()
    tables = {p.name for p in source.iterdir() if p.is_dir() and any(p.glob("*.parquet"))}
    for p in source.iterdir():
        if p.name not in tables:
            (out / p.name).symlink_to(p)
    with tempfile.TemporaryDirectory(dir=out) as spill, duckdb.connect() as con:
        con.execute(f"SET temp_directory = '{spill}'")
        con.execute("SET memory_limit = '4GB'")
        con.execute("SET preserve_insertion_order = false")

        def read(table: str) -> str:
            return f"read_parquet({_files(source / table)}, union_by_name = true)"

        def copy(table: str, where: str) -> None:
            (out / table).mkdir()
            con.execute(
                f"COPY (SELECT * FROM {read(table)} WHERE {where}) "  # noqa: S608
                f"TO '{out / table / 'debts.parquet'}' (FORMAT PARQUET)"
            )

        con.execute(
            "CREATE TEMP TABLE debt AS SELECT DISTINCT instrument_uid AS uid "  # noqa: S608
            f"FROM {read('instrument')} WHERE list_contains($types, doc_type)",
            {"types": types},
        )
        con.execute("CREATE TEMP TABLE keep AS SELECT uid FROM debt")
        if "instrument_ref" in tables:
            con.execute(
                "INSERT INTO keep SELECT DISTINCT from_uid "  # noqa: S608
                f"FROM {read('instrument_ref')} WHERE to_uid IN (SELECT uid FROM debt) "
                "AND from_uid NOT IN (SELECT uid FROM debt)"
            )
        for table in sorted(tables):
            columns = {
                r[0]
                for r in con.execute(f"DESCRIBE SELECT * FROM {read(table)}").fetchall()  # noqa: S608
            }
            if table == "instrument_ref":
                copy(
                    table,
                    "from_uid IN (SELECT uid FROM keep) OR to_uid IN (SELECT uid FROM keep)",
                )
            elif "instrument_uid" in columns:
                copy(table, "instrument_uid IN (SELECT uid FROM keep)")
            elif table == "party" and tables >= {"instrument_party"}:
                copy(
                    table,
                    f"party_id IN (SELECT party_id FROM {read('instrument_party')} "  # noqa: S608
                    "WHERE instrument_uid IN (SELECT uid FROM keep))",
                )
            else:
                (out / table).symlink_to(source / table)


@contextmanager
def trimmed_lake(lake: Path, sources: Mapping[str, list[str]], work: Path) -> Iterator[Path]:
    """A lake folder inside `work`, deleted afterwards, where each of `sources`
    ({source: debt doc types}) holds only its debts. With none of them in the lake, the lake
    itself."""
    here = {
        s: types for s, types in sources.items() if any((lake / s / "instrument").glob("*.parquet"))
    }
    if not here:
        yield lake
        return
    work.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=".lake-", dir=work)).resolve()
    try:
        for p in lake.resolve().iterdir():
            if p.name in here:
                _trim(p, here[p.name], folder / p.name)
            else:
                (folder / p.name).symlink_to(p)
        yield folder
    finally:
        shutil.rmtree(folder)
