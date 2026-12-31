"""Child-support and hospital / medical liens among a county's recorded documents and in
Colorado's state lien filings: stored, and kept out of searches across people (owner,
2026-12-31).

A restricted debt kind (config/debt_kinds.yaml restricted_kinds) hides a whole source. These
liens sit beside a county's deeds and mortgages, or a state's UCC filings, so they are told
apart by the type printed (recorder_platform.support_or_medical_lien, the rule new recorder
loads drop them by). A release, correction, extension or the like that cites only such liens is
one of them, whatever its own type says.

The index keeps the document and its parcel, so the parcel's own lien list and its equity still
count it, and leaves out who is named on it: no name search, lead, candidate, network or
category can reach a person through it. Someone also named on another document stays, with that
one. The lake is never touched. Any other source is not read this way: a permit's or an
inspection's printed type can be a business's name ("... ANIMAL HOSPITAL")."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path

import duckdb

# Sources outside config/recorders/ whose printed type is the kind of lien (co_ucc: "Hospital
# lien", "Hospital lien amendment-termination").
FILINGS = frozenset({"co.sos.ucc"})
# Papers about another document: hidden with it when they cite nothing else.
ABOUT = ("RELEASE", "PARTIAL_RELEASE", "EXTENSION", "MODIFICATION", "ASSIGNMENT", "SUBORDINATION")
# Unless its own type names another kind of lien: the document it is about was not stored.
OTHER_LIEN = "mortg|mtg|deed|trust|tax|judg|jdg|mechanic"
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
    """Which of the types a county recorder index (or one of FILINGS) prints are child-support
    or hospital / medical lien records (their releases and amendments too)."""
    from equity.adapters.recorder_platform import support_or_medical_lien

    path = _configs(folder).get(source_id)
    if path is None and source_id not in FILINGS:
        return []
    codes = _codes(path) if path else frozenset()
    return sorted(t for t in printed if support_or_medical_lien(t) or _key(t) in codes)


def sync(con: duckdb.DuckDBPyConnection, source_id: str | None = None) -> int:
    """Refill, of one source or of all, restricted_types (source_id, doc_type_raw) from the
    types its stored documents print, and restricted_documents (source_id, instrument_uid): the
    documents of those types and the papers that cite only them. Returns those documents."""
    con.execute("CREATE TABLE IF NOT EXISTS restricted_types "
                "(source_id VARCHAR, doc_type_raw VARCHAR)")  # fmt: skip
    con.execute("CREATE TABLE IF NOT EXISTS restricted_documents "
                "(source_id VARCHAR, instrument_uid VARCHAR)")  # fmt: skip
    one, args = (" WHERE source_id = ?", [source_id]) if source_id else ("", [])
    for table in ("restricted_types", "restricted_documents"):
        con.execute(f"DELETE FROM {table}{one}", args)  # noqa: S608
    every = _configs().keys() | FILINGS
    ids = sorted({source_id} & every if source_id else every)
    printed: dict[str, list[str]] = {}
    for sid, raw in con.execute(
        "SELECT DISTINCT source_id, doc_type_raw FROM instruments "
        "WHERE doc_type_raw IS NOT NULL AND source_id IN (SELECT unnest(?::VARCHAR[]))",
        [ids],
    ).fetchall():
        printed.setdefault(str(sid), []).append(str(raw))
    rows = [[sid, t] for sid in sorted(printed) for t in hidden_types(sid, printed[sid])]
    if not rows:
        return 0
    con.executemany("INSERT INTO restricted_types VALUES (?, ?)", rows)
    # a number shared by two documents (two on one page) is hidden only when both are
    con.execute(
        f"""INSERT INTO restricted_documents
        WITH rt AS (FROM restricted_types{one}), hit AS (
            SELECT DISTINCT i.source_id, i.instrument_uid FROM instruments i
            SEMI JOIN rt ON rt.source_id = i.source_id AND rt.doc_type_raw = i.doc_type_raw
        )
        FROM hit ANTI JOIN (
            SELECT i.source_id, i.instrument_uid FROM instruments i
            SEMI JOIN hit USING (source_id, instrument_uid)
            ANTI JOIN rt ON rt.source_id = i.source_id AND rt.doc_type_raw = i.doc_type_raw
        ) other USING (source_id, instrument_uid)""",  # noqa: S608
        args,
    )
    more = 1
    while more:  # then the papers about those, the papers about those papers, ...
        got = con.execute(
            f"""INSERT INTO restricted_documents
            WITH d AS (FROM restricted_documents{one}), about AS (
                SELECT r.source_id, r.from_uid FROM instrument_refs r
                JOIN d ON d.source_id = r.source_id AND d.instrument_uid = r.to_uid
            )
            SELECT i.source_id, i.instrument_uid FROM instruments i
            SEMI JOIN about a ON a.source_id = i.source_id AND a.from_uid = i.instrument_uid
            ANTI JOIN d ON d.source_id = i.source_id AND d.instrument_uid = i.instrument_uid
            ANTI JOIN (  -- it cites an ordinary document too
                SELECT r.source_id, r.from_uid FROM instrument_refs r
                SEMI JOIN about USING (source_id, from_uid)
                ANTI JOIN d ON d.source_id = r.source_id AND d.instrument_uid = r.to_uid
            ) o ON o.source_id = i.source_id AND o.from_uid = i.instrument_uid
            GROUP BY ALL
            HAVING bool_and(i.doc_type IN {ABOUT!r} AND NOT
                            regexp_matches(coalesce(i.doc_type_raw, ''), '{OTHER_LIEN}', 'i'))""",  # noqa: S608
            args,
        ).fetchone()
        more = int(got[0]) if got else 0
    n = con.execute(f"SELECT count(*) FROM restricted_documents{one}", args).fetchone()  # noqa: S608
    return int(n[0]) if n else 0


def _stored(con: duckdb.DuckDBPyConnection, table: str = "restricted_documents") -> bool:
    """Whether the index stores any (one built before the rule has no table)."""
    there = con.execute(
        "SELECT 1 FROM duckdb_tables() WHERE table_name = ? AND NOT temporary", [table]
    ).fetchone()
    return bool(there and con.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone())  # noqa: S608


def types(con: duckdb.DuckDBPyConnection) -> set[tuple[str, str]]:
    """The stored (source_id, printed type) pairs."""
    if not _stored(con, "restricted_types"):
        return set()
    return {(str(s), str(t)) for s, t in con.execute("FROM restricted_types").fetchall()}


def hidden(con: duckdb.DuckDBPyConnection, uids: Iterable[str]) -> set[tuple[str, str]]:
    """Which documents with these instrument_uids are hidden: (source_id, instrument_uid)."""
    if not _stored(con):
        return set()
    rows = con.execute(
        "SELECT source_id, instrument_uid FROM restricted_documents "
        "WHERE instrument_uid IN (SELECT unnest(?::VARCHAR[]))",
        [sorted(uids)],
    ).fetchall()
    return {(str(s), str(u)) for s, u in rows}


def not_hidden(con: duckdb.DuckDBPyConnection, alias: str) -> str:
    """An SQL condition (" AND NOT EXISTS ...") leaving out these documents, for an
    `instruments` row called alias; "" where the index stores none."""
    if not _stored(con):
        return ""
    return (f" AND NOT EXISTS (SELECT 1 FROM restricted_documents rd WHERE rd.source_id = "  # noqa: S608
            f"{alias}.source_id AND rd.instrument_uid = {alias}.instrument_uid)")  # fmt: skip


def named(con: duckdb.DuckDBPyConnection) -> bool:
    """Whether the index still names anyone on these documents."""
    return bool(
        con.execute("""SELECT 1 FROM instrument_parties
        SEMI JOIN restricted_documents USING (source_id, instrument_uid) LIMIT 1""").fetchone()
    )


def withhold(con: duckdb.DuckDBPyConnection, source_id: str | None = None) -> dict[str, int]:
    """Take out of the index who is named on these documents (after sync): the links, and
    the name of anyone named nowhere else in that source. Returns rows taken out per table."""
    out: dict[str, int] = {}

    def delete(table: str, where: str) -> None:
        n = con.execute(f"DELETE FROM {table} WHERE {where}").fetchone()  # noqa: S608
        if n and n[0]:
            out[table] = int(n[0])

    one, args = (" WHERE source_id = ?", [source_id]) if source_id else ("", [])
    con.execute(f"CREATE OR REPLACE TEMP TABLE _rd_docs AS FROM restricted_documents{one}", args)
    con.execute("""CREATE OR REPLACE TEMP TABLE _rd_who AS
        SELECT DISTINCT source_id, party_id FROM instrument_parties
        SEMI JOIN _rd_docs USING (source_id, instrument_uid)""")
    found = con.execute("SELECT count(*) FROM _rd_who").fetchone()
    if found and found[0]:
        # their ids are kept, for the matcher's totals (withhold_matches)
        con.execute("""CREATE TABLE IF NOT EXISTS restricted_parties
            (source_id VARCHAR, party_id VARCHAR)""")
        con.execute("""INSERT INTO restricted_parties
            SELECT * FROM _rd_who ANTI JOIN restricted_parties USING (source_id, party_id)""")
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
    """Take out the stored matcher rows about these documents, and the totals of anyone named
    on one (a debtor's, a person's: no total is better than one that counts them), until the
    matcher itself leaves them out (after withhold). Returns how many."""
    n = 0

    def delete(table: str, where: str) -> None:
        nonlocal n
        row = con.execute(f"DELETE FROM {table} WHERE {where}").fetchone()  # noqa: S608
        n += int(row[0]) if row else 0

    docs = "(SELECT instrument_uid FROM restricted_documents)"
    if _stored(con, "restricted_parties"):
        who = "(SELECT party_id FROM restricted_parties)"
        delete(
            "m_people",
            f"""(state, person_id) IN
            (SELECT (state, person_id) FROM m_person_of WHERE party_id IN {who})""",  # noqa: S608
        )
        delete("m_debtor_summary", f"debtor_party_id IN {who}")
    columns = con.execute("""SELECT table_name, column_name FROM duckdb_columns()
        WHERE NOT internal AND starts_with(table_name, 'm_')
          AND column_name IN ('instrument_uid', 'debt_uid', 'uid') ORDER BY ALL""").fetchall()
    for t, col in columns:
        delete(str(t), f"{col} IN {docs}")
    return n
