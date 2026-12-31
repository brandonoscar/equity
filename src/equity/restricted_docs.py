"""Child-support and hospital / medical liens in the county recorder indexes: stored, and kept
out of searches across people (owner, 2026-12-31).

A restricted debt kind (config/debt_kinds.yaml restricted_kinds) hides a whole source. These
liens sit inside ordinary recorder indexes, beside the county's deeds and mortgages, so they are
told apart by the type the county prints (recorder_platform.support_or_medical_lien, the rule
new loads drop them by).

The index keeps the document and its parcel, so the parcel's own lien list and its equity still
count it, and leaves out who is named on it: no name search, lead, candidate, network or
category can reach a person through it. Someone also named on another document stays, with that
one. The lake is never touched. A source with no recorder config is not read this way: a permit's
or an inspection's printed type can be a business's name ("... ANIMAL HOSPITAL")."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path

import duckdb

LABELS = ("name", "desc", "description", "label")  # a config's keys for what a code means
# Where a party can also be named: anyone found here stays in the index.
NAMED_IN = ("instrument_parties", "owners", "owner_history", "case_parties", "business_roles")


@lru_cache(maxsize=4)
def _configs(folder: Path | None = None) -> dict[str, Path]:
    """source_id -> its recorder config."""
    from equity.adapters.recorder_platform import RECORDERS_DIR
    from equity.chain_of_title import CONFIG_SOURCES

    return {
        sid: path
        for path in sorted((folder or RECORDERS_DIR).rglob("*.yaml"))
        for sid in CONFIG_SOURCES.get(path.stem) or (path.stem,)
    }


def _key(text: str) -> str:
    return " ".join(text.upper().removesuffix(" (SATISFIED)").split())


@lru_cache(maxsize=1024)
def _codes(path: Path) -> frozenset[str]:
    """What an adapter may store for a type the config calls a support or medical lien: its
    code, and its name unless another type the county keeps has that name too."""
    from equity.adapters.recorder_platform import _parsed, support_or_medical_lien

    data = _parsed(path.read_text(encoding="utf-8"))
    if not isinstance(data, Mapping):
        return frozenset()
    hide: set[str] = set()
    keep: set[str] = set()
    for part in ("codes", "types", "exclude_codes"):
        entries = data.get(part)
        for code, v in entries.items() if isinstance(entries, Mapping) else ():
            says = [str(v[k]) for k in LABELS if v.get(k)] if isinstance(
                v, Mapping) else [v] if isinstance(v, str) else []  # fmt: skip
            hit = support_or_medical_lien(" ".join([*says, str(code)]))
            (hide if hit else keep).update(_key(x) for x in (str(code), *says))
    return frozenset(hide - keep)


def hidden_types(source_id: str, printed: Iterable[str], folder: Path | None = None) -> list[str]:
    """Which of the types a county recorder index prints are child-support or hospital /
    medical lien records (their releases and amendments too)."""
    from equity.adapters.recorder_platform import support_or_medical_lien

    path = _configs(folder).get(source_id)
    if path is None:
        return []
    codes = _codes(path)
    return sorted(t for t in printed if support_or_medical_lien(t) or _key(t) in codes)


def sync_types(con: duckdb.DuckDBPyConnection, source_id: str | None = None) -> int:
    """Refill restricted_types (source_id, doc_type_raw), of one source or of all, from the
    types its stored documents print. Returns the rows now stored for it."""
    con.execute("CREATE TABLE IF NOT EXISTS restricted_types "
                "(source_id VARCHAR, doc_type_raw VARCHAR)")  # fmt: skip
    if source_id:
        con.execute("DELETE FROM restricted_types WHERE source_id = ?", [source_id])
    else:
        con.execute("DELETE FROM restricted_types")
    ids = sorted({source_id} & _configs().keys() if source_id else _configs())
    printed: dict[str, list[str]] = {}
    for sid, raw in con.execute(
        "SELECT DISTINCT source_id, doc_type_raw FROM instruments "
        "WHERE doc_type_raw IS NOT NULL AND source_id IN (SELECT unnest(?::VARCHAR[]))",
        [ids],
    ).fetchall():
        printed.setdefault(str(sid), []).append(str(raw))
    rows = [[sid, t] for sid in sorted(printed) for t in hidden_types(sid, printed[sid])]
    if rows:
        con.executemany("INSERT INTO restricted_types VALUES (?, ?)", rows)
    return len(rows)


def _exists(con: duckdb.DuckDBPyConnection) -> bool:
    return bool(con.execute("SELECT 1 FROM duckdb_tables() WHERE table_name = "
                            "'restricted_types' AND NOT temporary").fetchone())  # fmt: skip


def types(con: duckdb.DuckDBPyConnection) -> set[tuple[str, str]]:
    """The stored (source_id, printed type) pairs; empty in an index built before them."""
    if not _exists(con):
        return set()
    return {(str(s), str(t)) for s, t in con.execute("FROM restricted_types").fetchall()}


def not_hidden(con: duckdb.DuckDBPyConnection, alias: str) -> str:
    """An SQL condition (" AND NOT EXISTS ...") leaving out these documents, for an
    `instruments` row called alias; "" where the index stores none."""
    if not types(con):
        return ""
    return (f" AND NOT EXISTS (SELECT 1 FROM restricted_types rt WHERE rt.source_id = "  # noqa: S608
            f"{alias}.source_id AND rt.doc_type_raw = {alias}.doc_type_raw)")  # fmt: skip


def named(con: duckdb.DuckDBPyConnection) -> bool:
    """Whether the index still names anyone on these documents."""
    return bool(
        con.execute("""SELECT 1 FROM instrument_parties ip
        JOIN instruments i USING (source_id, instrument_uid)
        JOIN restricted_types rt
          ON rt.source_id = i.source_id AND rt.doc_type_raw = i.doc_type_raw LIMIT 1""").fetchone()
    )


def withhold(con: duckdb.DuckDBPyConnection, source_id: str | None = None) -> dict[str, int]:
    """Take out of the index who is named on these documents (after sync_types): the links, and
    the name of anyone named nowhere else in that source. Returns rows taken out per table."""
    out: dict[str, int] = {}

    def delete(table: str, where: str) -> None:
        n = con.execute(f"DELETE FROM {table} WHERE {where}").fetchone()  # noqa: S608
        if n and n[0]:
            out[table] = int(n[0])

    one, args = (" AND i.source_id = ?", [source_id]) if source_id else ("", [])
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE _rd_docs AS
        SELECT DISTINCT i.source_id, i.instrument_uid
        FROM instruments i JOIN restricted_types rt
          ON rt.source_id = i.source_id AND rt.doc_type_raw = i.doc_type_raw{one}""",  # noqa: S608
        args,
    )
    con.execute("""CREATE OR REPLACE TEMP TABLE _rd_who AS
        SELECT DISTINCT source_id, party_id FROM instrument_parties
        SEMI JOIN _rd_docs USING (source_id, instrument_uid)""")
    found = con.execute("SELECT count(*) FROM _rd_who").fetchone()
    if found and found[0]:
        delete("instrument_parties", "(source_id, instrument_uid) IN (FROM _rd_docs)")
        named_in = " UNION ".join(
            f"SELECT source_id, party_id FROM {t} SEMI JOIN _rd_who USING (source_id, party_id)"  # noqa: S608
            for t in NAMED_IN
        )
        con.execute(f"""CREATE OR REPLACE TEMP TABLE _rd_gone AS
            SELECT * FROM _rd_who ANTI JOIN ({named_in}) k USING (source_id, party_id)""")  # noqa: S608
        delete("names", "(source_id, party_id) IN (FROM _rd_gone)")
        # the words only those names had there (a source being read stores its words later)
        con.execute("""CREATE OR REPLACE TEMP TABLE _rd_keys AS
            SELECT source_id, name_key FROM names
            WHERE name_key IS NOT NULL AND source_id IN (SELECT source_id FROM _rd_gone)
            UNION SELECT source_id, name_key FROM businesses
            WHERE name_key IS NOT NULL AND source_id IN (SELECT source_id FROM _rd_gone)""")
        delete(
            "name_words",
            """source_id IN (SELECT source_id FROM _rd_gone)
            AND (source_id, name_key) NOT IN (FROM _rd_keys)""",
        )
    for t in ("_rd_docs", "_rd_who", "_rd_gone", "_rd_keys"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    return out


def withhold_matches(con: duckdb.DuckDBPyConnection) -> int:
    """Take out the stored matcher rows about these documents, until the matcher itself leaves
    them out. Returns how many."""
    columns = con.execute("""SELECT table_name, column_name FROM duckdb_columns()
        WHERE NOT internal AND starts_with(table_name, 'm_')
          AND column_name IN ('instrument_uid', 'debt_uid', 'uid') ORDER BY ALL""").fetchall()
    n = 0
    for t, col in columns:
        row = con.execute(f"""DELETE FROM {t} WHERE {col} IN (
            SELECT i.instrument_uid FROM instruments i JOIN restricted_types rt
              ON rt.source_id = i.source_id AND rt.doc_type_raw = i.doc_type_raw)""").fetchone()  # noqa: S608
        n += int(row[0]) if row else 0
    return n
