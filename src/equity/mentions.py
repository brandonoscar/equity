"""Build the mentions table (docs/mentions.md): one row for every time a value — a name,
address, parcel, document, case or business — appears in the lake, with its role, the record
(container) it appeared in, the source and a date.

    uv run python -m equity.mentions build --sources oh.noble.parcels ... --out data/mentions

A row's `record` is the container the value appeared in — an `instrument_uid`, a `case_uid` or a
`parcel_uid` — so every value co-mentioned in the same record shares that key. That is what lets
a two-step search go value -> records -> the records' other values (piece 6, "everyone tied to
this debt"). A party-derived row (a name, a business, a party's mailing address) also carries
`party` = `source_id:party_id`, the resolved entity, so the second step can follow the one
entity's records instead of every stranger who shares its name (a bare name key over-connects).

The table is written three times, once per sort order (value, address, record), split into 256
groups by a hash of the sort key, each group in blocks of about 20,000 rows. Every block is its
own Parquet file, and each group carries a `_map.json` of every block's lowest and highest key,
so a reader (equity.remote_lookup) downloads only the blocks a lookup needs.

This module only writes local files. It never uploads to shared storage (the piece's rule);
equity.lake_sync does that, and only with the owner's yes.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path

import duckdb

from equity.matching.resolve import STOP
from equity.matching.review import street_macro

ORDERS = ("value", "address", "record")
GROUPS = 256
BLOCK_ROWS = 20_000
KINDS = ("name", "address", "parcel", "document", "case", "business")

# Columns the extractor reads from each lake table, with the type to cast to. A source that
# lacks a column reads it as NULL (TRY_CAST), as equity.matching.resolve._view does, so the
# mixed recorder / judgment / parcel table families all load through one path. Container ids
# (instrument_uid, case_uid, parcel_uid) are the join keys that tie co-mentions together.
WANT: dict[str, dict[str, str]] = {
    "party": {"party_id": "VARCHAR", "raw_name": "VARCHAR", "party_kind": "VARCHAR",
              "address_id": "VARCHAR", "source_id": "VARCHAR"},
    "address": {"address_id": "VARCHAR", "line1": "VARCHAR", "line2": "VARCHAR",
                "city": "VARCHAR", "state": "VARCHAR", "zip5": "VARCHAR"},
    "instrument": {"instrument_uid": "VARCHAR", "instrument_number": "VARCHAR",
                   "doc_type": "VARCHAR", "recorded_on": "DATE", "source_id": "VARCHAR"},
    "instrument_party": {"instrument_uid": "VARCHAR", "party_id": "VARCHAR", "role": "VARCHAR",
                         "source_id": "VARCHAR"},
    "instrument_parcel": {"instrument_uid": "VARCHAR", "parcel_uid": "VARCHAR",
                          "source_id": "VARCHAR"},
    "parcel": {"parcel_uid": "VARCHAR", "parid_raw": "VARCHAR", "situs_address_id": "VARCHAR",
               "source_id": "VARCHAR"},
    "owner_snapshot": {"parcel_uid": "VARCHAR", "party_id": "VARCHAR", "observed_on": "DATE",
                       "source_id": "VARCHAR"},
    "court_case": {"case_uid": "VARCHAR", "case_number_raw": "VARCHAR",
                   "case_number_norm": "VARCHAR", "filed_on": "DATE", "source_id": "VARCHAR"},
    "case_party": {"case_uid": "VARCHAR", "party_id": "VARCHAR", "role": "VARCHAR",
                   "source_id": "VARCHAR"},
    "judgment": {"judgment_uid": "VARCHAR", "case_uid": "VARCHAR", "entered_on": "DATE",
                 "source_id": "VARCHAR"},
    "judgment_obligor": {"judgment_uid": "VARCHAR", "party_id": "VARCHAR", "role": "VARCHAR",
                         "source_id": "VARCHAR"},
}  # fmt: skip


def _files(lake: Path, sources: Iterable[str], table: str) -> list[str] | None:
    files = [str(p) for s in sources for p in sorted((lake / s / table).glob("*.parquet"))]
    return files or None


def _view(con: duckdb.DuckDBPyConnection, name: str, lake: Path, sources: Iterable[str],
          table: str) -> bool:  # fmt: skip
    """Create temp view `name` with exactly WANT[table]'s columns (missing ones NULL). Returns
    False and makes no view when no source has the table."""
    files = _files(lake, sources, table)
    if files is None:
        return False
    # Same name, same data: a few names (m_party) are requested from more than one part. Since
    # these are now tables, and a view already built on one would block replacing it, reuse the
    # table already materialised in this connection. stage_source uses a fresh connection per
    # source, so a name never carries another source's rows.
    if con.execute(
        "SELECT 1 FROM (SELECT table_name AS nm FROM duckdb_tables() "
        "UNION ALL SELECT view_name FROM duckdb_views()) WHERE nm = ?",
        [name],
    ).fetchone():
        return True
    rel = f"read_parquet({files}, union_by_name=true)"
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()}  # noqa: S608
    cols = ", ".join(
        f"TRY_CAST({c} AS {t}) AS {c}" if c in have else f"NULL::{t} AS {c}"
        for c, t in WANT[table].items()
    )
    # A TABLE, not a VIEW: a lake table is split into ~1,800 small Parquet files, and the parts
    # reference the same table several times (party three ways, court_case and case_party twice).
    # A view re-scans every file on each reference and holds a read buffer per file open at once,
    # which on a county's judgment tables ran the temp space to tens of GB. Reading each table
    # once into a small temp table makes every later reference free.
    con.execute(f"CREATE OR REPLACE TEMP TABLE {name} AS SELECT {cols} FROM {rel}")  # noqa: S608
    return True


def register_macros(con: duckdb.DuckDBPyConnection) -> None:
    """name_key and the value_key normalisers. name_key and street_norm match the matcher
    (equity.matching.resolve / review) so the mentions key is the key search uses."""
    street_macro(con)  # po_box, street_norm, house_no
    stop = ", ".join(f"'{w}'" for w in STOP)
    con.execute(f"""
        CREATE OR REPLACE MACRO name_key(n) AS array_to_string(list_sort(list_distinct(
            list_filter(string_split(trim(regexp_replace(upper(coalesce(n, '')),
                '[^A-Z0-9]+', ' ', 'g')), ' '),
            lambda w: length(w) >= 1 AND w NOT IN ({stop})))), ' ');
        -- A document or case number reduced to letters and digits, upper case.
        CREATE OR REPLACE MACRO ident_key(s) AS
            regexp_replace(upper(coalesce(s, '')), '[^A-Z0-9]+', '', 'g');
        -- An address's lookup key: normalised street, then ZIP when present.
        CREATE OR REPLACE MACRO addr_key(line1, zip5) AS
            CASE WHEN street_norm(line1) = '' THEN ''
                 WHEN zip5 IS NULL OR zip5 = '' THEN street_norm(line1)
                 ELSE street_norm(line1) || '|' || zip5 END;
        -- A display address from its parts, spaces collapsed.
        CREATE OR REPLACE MACRO addr_value(l1, l2, city, st, zip5) AS trim(regexp_replace(
            concat_ws(' ', l1, l2, city, st, zip5), '\\s+', ' ', 'g'));
    """)


# Each entry: a name/business comes from a link table joined to `party`, and sits in the
# container the link names. (link view, container column, role expression, a (source, container,
# date-column) view to date it by, or None.)
def _name_parts(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> list[str]:
    if not _view(con, "m_party", lake, sources, "party"):
        return []
    con.execute("""
        CREATE OR REPLACE TEMP VIEW m_pn AS
        SELECT source_id, party_id, raw_name, address_id,
               name_key(raw_name) AS nkey,
               CASE WHEN upper(coalesce(party_kind, '')) = 'ORG'
                    THEN 'business' ELSE 'name' END AS kind
        FROM m_party WHERE party_id IS NOT NULL AND name_key(raw_name) <> ''
    """)
    out: list[str] = []
    # Names on recorded instruments: role is the party's role, date is the instrument's.
    if _view(con, "m_ip", lake, sources, "instrument_party"):
        _view(con, "m_inst", lake, sources, "instrument")
        out.append("""
            SELECT pn.raw_name AS value, pn.nkey AS value_key, pn.kind,
                   lower(coalesce(ip.role, '')) AS role,
                   ip.instrument_uid AS record, concat_ws(':', ip.source_id, pn.party_id) AS party,
                   ip.source_id AS source, i.recorded_on AS date
            FROM m_ip ip JOIN m_pn pn ON pn.source_id = ip.source_id AND pn.party_id = ip.party_id
            LEFT JOIN m_inst i
                ON i.source_id = ip.source_id AND i.instrument_uid = ip.instrument_uid
            WHERE ip.instrument_uid IS NOT NULL
        """)
    # Names on court cases (plaintiff, defendant, ...): date is the case's filing date.
    if _view(con, "m_cp", lake, sources, "case_party"):
        _view(con, "m_cc", lake, sources, "court_case")
        out.append("""
            SELECT pn.raw_name AS value, pn.nkey AS value_key, pn.kind AS kind,
                   lower(coalesce(cp.role, '')) AS role,
                   cp.case_uid AS record, concat_ws(':', cp.source_id, pn.party_id) AS party,
                   cp.source_id AS source, cc.filed_on AS date
            FROM m_cp cp JOIN m_pn pn ON pn.source_id = cp.source_id AND pn.party_id = cp.party_id
            LEFT JOIN m_cc cc ON cc.source_id = cp.source_id AND cc.case_uid = cp.case_uid
            WHERE cp.case_uid IS NOT NULL
        """)
    # Judgment debtors (obligors): the capacity in which they owe, in the judgment's case.
    if _view(con, "m_jo", lake, sources, "judgment_obligor") and _view(
        con, "m_judg", lake, sources, "judgment"
    ):
        out.append("""
            SELECT pn.raw_name AS value, pn.nkey AS value_key, pn.kind AS kind,
                   lower(coalesce(jo.role, 'principal')) AS role,
                   j.case_uid AS record, concat_ws(':', jo.source_id, pn.party_id) AS party,
                   jo.source_id AS source, j.entered_on AS date
            FROM m_jo jo
            JOIN m_judg j ON j.source_id = jo.source_id AND j.judgment_uid = jo.judgment_uid
            JOIN m_pn pn ON pn.source_id = jo.source_id AND pn.party_id = jo.party_id
            WHERE j.case_uid IS NOT NULL
        """)
    # Owners of record from the parcel roll.
    if _view(con, "m_owner", lake, sources, "owner_snapshot"):
        out.append("""
            SELECT pn.raw_name AS value, pn.nkey AS value_key, pn.kind AS kind, 'owner' AS role,
                   o.parcel_uid AS record, concat_ws(':', o.source_id, pn.party_id) AS party,
                   o.source_id AS source, o.observed_on AS date
            FROM m_owner o JOIN m_pn pn ON pn.source_id = o.source_id AND pn.party_id = o.party_id
            WHERE o.parcel_uid IS NOT NULL
        """)
    return out


def _addr_parts(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> list[str]:
    if not _view(con, "m_addr_raw", lake, sources, "address"):
        return []
    # An address_id is a content hash, but a source's address table can repeat it many times
    # (one source had 17k rows for 8k ids, one id on 268 rows). Every copy carries the same
    # line/zip, so a join on address_id would fan a party's one mailing address into hundreds of
    # identical rows that the final DISTINCT then collapses anyway. Keep one row per id so the
    # intermediate never explodes; the output is unchanged.
    con.execute(
        "CREATE OR REPLACE TEMP VIEW m_addr AS SELECT address_id, line1, line2, city, state, "
        "zip5 FROM m_addr_raw QUALIFY row_number() OVER (PARTITION BY address_id "
        "ORDER BY line1, line2, city, state, zip5) = 1"
    )
    out: list[str] = []
    val = "addr_value(a.line1, a.line2, a.city, a.state, a.zip5)"
    key = "addr_key(a.line1, a.zip5)"
    # A party's mailing address sits in every record that party appears in.
    if _view(con, "m_party", lake, sources, "party"):
        con.execute(
            "CREATE OR REPLACE TEMP VIEW m_pa AS SELECT source_id, party_id, address_id "
            "FROM m_party WHERE address_id IS NOT NULL"
        )
        links = [
            ("instrument_party", "m_ipa", "instrument_uid"),
            ("case_party", "m_cpa", "case_uid"),
            ("owner_snapshot", "m_owa", "parcel_uid"),
        ]
        for table, lv, cont in links:
            if _view(con, lv, lake, sources, table):
                out.append(
                    f"SELECT {val} AS value, {key} AS value_key, 'address' AS kind, "  # noqa: S608
                    f"'mailing' AS role, l.{cont} AS record, "
                    f"concat_ws(':', l.source_id, pa.party_id) AS party, l.source_id AS source, "
                    f"NULL::DATE AS date FROM {lv} l "
                    f"JOIN m_pa pa ON pa.source_id = l.source_id AND pa.party_id = l.party_id "
                    f"JOIN m_addr a ON a.address_id = pa.address_id "
                    f"WHERE l.{cont} IS NOT NULL AND {key} <> ''"
                )
    # A parcel's situs address sits in that parcel.
    if _view(con, "m_parcel", lake, sources, "parcel"):
        out.append(
            f"SELECT {val} AS value, {key} AS value_key, 'address' AS kind, "  # noqa: S608
            f"'situs' AS role, p.parcel_uid AS record, NULL::VARCHAR AS party, "
            f"p.source_id AS source, NULL::DATE AS date FROM m_parcel p "
            f"JOIN m_addr a ON a.address_id = p.situs_address_id "
            f"WHERE p.situs_address_id IS NOT NULL AND {key} <> ''"
        )
    return out


def _parcel_doc_case_parts(
    con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]
) -> list[str]:
    out: list[str] = []
    # Parcels: the canonical parcel_uid in its own record, the raw county number when it differs,
    # and the parcel as it appears on an instrument (shares that instrument's record).
    if _view(con, "m_parcel2", lake, sources, "parcel"):
        out.append("""
            SELECT parcel_uid AS value, parcel_uid AS value_key, 'parcel' AS kind,
                   'subject' AS role, parcel_uid AS record, NULL::VARCHAR AS party,
                   source_id AS source, NULL::DATE AS date
            FROM m_parcel2 WHERE parcel_uid IS NOT NULL AND parcel_uid <> ''
            UNION ALL
            SELECT parid_raw, ident_key(parid_raw), 'parcel', 'subject', parcel_uid,
                   NULL::VARCHAR, source_id, NULL::DATE
            FROM m_parcel2 WHERE parcel_uid IS NOT NULL AND parid_raw IS NOT NULL
              AND ident_key(parid_raw) <> '' AND ident_key(parid_raw) <> ident_key(parcel_uid)
        """)
    if _view(con, "m_ipar", lake, sources, "instrument_parcel"):
        out.append("""
            SELECT parcel_uid AS value, parcel_uid AS value_key, 'parcel' AS kind,
                   'on_instrument' AS role,
                   instrument_uid AS record, NULL::VARCHAR AS party,
                   source_id AS source, NULL::DATE AS date
            FROM m_ipar
            WHERE parcel_uid IS NOT NULL AND parcel_uid <> '' AND instrument_uid IS NOT NULL
        """)
    # Documents: a recorded instrument's number, its doc type the role.
    if _view(con, "m_inst2", lake, sources, "instrument"):
        out.append("""
            SELECT instrument_number AS value, ident_key(instrument_number) AS value_key,
                   'document' AS kind, lower(coalesce(doc_type, '')) AS role,
                   instrument_uid AS record, NULL::VARCHAR AS party,
                   source_id AS source, recorded_on AS date
            FROM m_inst2 WHERE instrument_number IS NOT NULL AND ident_key(instrument_number) <> ''
        """)
    # Cases: a court case's number.
    if _view(con, "m_cc2", lake, sources, "court_case"):
        out.append("""
            SELECT coalesce(case_number_raw, case_number_norm) AS value,
                   ident_key(coalesce(case_number_raw, case_number_norm)) AS value_key,
                   'case' AS kind, 'case' AS role, case_uid AS record, NULL::VARCHAR AS party,
                   source_id AS source, filed_on AS date
            FROM m_cc2 WHERE case_uid IS NOT NULL
              AND ident_key(coalesce(case_number_raw, case_number_norm)) <> ''
        """)
    return out


def build_table(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> int:
    """Create TEMP TABLE mentions(value, value_key, kind, role, record, source, date, n_records)
    and return its row count. Rows with an empty value_key are dropped."""
    register_macros(con)
    parts = (
        _name_parts(con, lake, sources)
        + _addr_parts(con, lake, sources)
        + _parcel_doc_case_parts(con, lake, sources)
    )
    if not parts:
        raise SystemExit("no mention rows: none of the chosen sources had a readable table")
    union = " UNION ALL ".join(f"SELECT * FROM ({p})" for p in parts)  # noqa: S608
    con.execute(f"CREATE OR REPLACE TEMP TABLE mentions AS SELECT DISTINCT * FROM ({union})")  # noqa: S608
    # Hub count: how many distinct records share a value_key within its kind.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE mentions2 AS
        SELECT m.*, h.n_records FROM mentions m JOIN (
            SELECT value_key, kind, count(DISTINCT record) AS n_records
            FROM mentions GROUP BY value_key, kind) h
        ON h.value_key = m.value_key AND h.kind = m.kind
    """)
    con.execute("DROP TABLE mentions")
    con.execute("ALTER TABLE mentions2 RENAME TO mentions")
    row = con.execute("SELECT count(*) FROM mentions").fetchone()
    return int(row[0]) if row else 0


def _sort_key(order: str) -> str:
    return "record" if order == "record" else "value_key"


def write_order(con: duckdb.DuckDBPyConnection, order: str, out: Path) -> dict[str, object]:
    """Write one sort order: 256 hash groups, each a folder of ~20k-row block Parquet files and
    a _map.json. Returns a manifest fragment for the order."""
    key = _sort_key(order)
    where = "WHERE kind = 'address'" if order == "address" else ""
    base = f"SELECT * FROM mentions {where}"  # noqa: S608
    # A stable group from the key: DuckDB hash() is 64-bit; mod 256 spreads evenly enough.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE ord AS
        SELECT *, (hash({key}) % {GROUPS})::INTEGER AS grp,
               row_number() OVER (PARTITION BY (hash({key}) % {GROUPS})
                                  ORDER BY {key}, kind, record) - 1 AS rn
        FROM ({base})
    """)  # noqa: S608
    total = con.execute("SELECT count(*) FROM ord").fetchone()
    n_rows = int(total[0]) if total else 0
    groups_written = 0
    for grp in range(GROUPS):
        rows = con.execute("SELECT count(*) FROM ord WHERE grp = ?", [grp]).fetchone()
        if not rows or not rows[0]:
            continue
        groups_written += 1
        gdir = out / order / f"{grp:03d}"
        gdir.mkdir(parents=True, exist_ok=True)
        blocks = []
        n = int(rows[0])
        for block, lo in enumerate(range(0, n, BLOCK_ROWS)):
            hi = lo + BLOCK_ROWS
            path = gdir / f"{block:04d}.parquet"
            con.execute(
                f"COPY (SELECT value, value_key, kind, role, record, party, source, date, "  # noqa: S608
                f"n_records FROM ord WHERE grp = {grp} AND rn >= {lo} AND rn < {hi} ORDER BY rn) "
                f"TO '{path}' (FORMAT parquet)"
            )
            mm = con.execute(
                f"SELECT min({key}), max({key}), count(*) FROM ord "  # noqa: S608
                f"WHERE grp = {grp} AND rn >= {lo} AND rn < {hi}"
            ).fetchone()
            assert mm is not None  # count(*) always returns a row
            blocks.append({"block": f"{block:04d}", "min": mm[0], "max": mm[1], "rows": int(mm[2])})
        (gdir / "_map.json").write_text(
            json.dumps(
                {
                    "order": order,
                    "group": f"{grp:03d}",
                    "key": key,
                    "block_rows": BLOCK_ROWS,
                    "blocks": blocks,
                },
                sort_keys=True,
            )
        )
    con.execute("DROP TABLE ord")
    return {"rows": n_rows, "groups": groups_written}


def _staged_name(source: str) -> str:
    return source.replace("/", "_") + ".parquet"


def stage_source(lake: Path, source: str, staging: Path) -> int:
    """Extract one source's mention rows to <staging>/<source>.parquet and return the row count.
    Scans only this source's lake tables, so re-staging one source never touches the others. A
    fresh connection per source keeps a table a source lacks from leaving a stale view behind."""
    con = duckdb.connect()
    register_macros(con)
    parts = (
        _name_parts(con, lake, [source])
        + _addr_parts(con, lake, [source])
        + _parcel_doc_case_parts(con, lake, [source])
    )
    staging.mkdir(parents=True, exist_ok=True)
    path = staging / _staged_name(source)
    if not parts:
        con.execute(
            "CREATE OR REPLACE TEMP TABLE one AS SELECT NULL::VARCHAR value, NULL::VARCHAR "
            "value_key, NULL::VARCHAR kind, NULL::VARCHAR role, NULL::VARCHAR record, "
            "NULL::VARCHAR party, NULL::VARCHAR source, NULL::DATE date WHERE false"
        )
    else:
        union = " UNION ALL ".join(f"SELECT * FROM ({p})" for p in parts)  # noqa: S608
        con.execute(f"CREATE OR REPLACE TEMP TABLE one AS SELECT DISTINCT * FROM ({union})")  # noqa: S608
    con.execute(f"COPY one TO '{path}' (FORMAT parquet)")
    row = con.execute("SELECT count(*) FROM one").fetchone()
    con.close()
    return int(row[0]) if row else 0


def assemble_table(con: duckdb.DuckDBPyConnection, staging: Path, sources: list[str]) -> int:
    """Create TEMP TABLE mentions from the staged per-source Parquet of `sources`, adding the
    global hub count. The one costly scan of each source's lake happened in stage_source; this
    only reads the small staged files."""
    files = [str(staging / _staged_name(s)) for s in sources]
    missing = [f for f in files if not Path(f).exists()]
    if missing:
        raise SystemExit(f"missing staged sources (stage them first): {missing}")
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE mentions AS "  # noqa: S608
        f"SELECT DISTINCT * FROM read_parquet({files}, union_by_name=true) "
        f"WHERE value_key IS NOT NULL"
    )
    con.execute("""
        CREATE OR REPLACE TEMP TABLE mentions2 AS
        SELECT m.*, h.n_records FROM mentions m JOIN (
            SELECT value_key, kind, count(DISTINCT record) AS n_records
            FROM mentions GROUP BY value_key, kind) h
        ON h.value_key = m.value_key AND h.kind = m.kind
    """)
    con.execute("DROP TABLE mentions")
    con.execute("ALTER TABLE mentions2 RENAME TO mentions")
    row = con.execute("SELECT count(*) FROM mentions").fetchone()
    return int(row[0]) if row else 0


def coverage(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    """What the built table actually covers, for the reader to show alongside every answer so a
    'nothing found' is never mistaken for 'not collected here'. Per source: row count, the span
    of dates the mentions carry (how old the data is), and which kinds it holds; plus the set of
    state prefixes present."""
    per_source: dict[str, dict[str, object]] = {}
    # Date span is "how old the data is", so compute it only over plausible dates: county feeds
    # carry stray values like year 0205 or 9926 that would otherwise make the span meaningless.
    for s, n, dmin, dmax in con.execute(
        "SELECT source, count(*), "
        "CAST(min(date) FILTER (date BETWEEN DATE '1900-01-01' AND DATE '2100-01-01') AS VARCHAR), "
        "CAST(max(date) FILTER (date BETWEEN DATE '1900-01-01' AND DATE '2100-01-01') AS VARCHAR) "
        "FROM mentions GROUP BY source ORDER BY source"
    ).fetchall():
        per_source[s] = {"rows": int(n), "date_min": dmin, "date_max": dmax, "kinds": []}
    for s, k in con.execute(
        "SELECT DISTINCT source, kind FROM mentions ORDER BY source, kind"
    ).fetchall():
        kinds = per_source[s]["kinds"]
        assert isinstance(kinds, list)
        kinds.append(k)
    states = sorted({s.split(".")[0] for s in per_source})
    return {"states": states, "per_source": per_source}


def build(
    lake: Path,
    sources: list[str],
    out: Path,
    build_id: str = "v1",
    update: list[str] | None = None,
) -> dict[str, object]:
    """Build (or update) a mentions build. With `update`, only those sources are re-extracted;
    every other source in `sources` is reused from its staged Parquet, so the rest is not
    rebuilt. The sorted block copies are always rewritten (keys hash across all 256 groups)."""
    root = out / build_id
    staging = root / "_staging"
    to_stage = update if update is not None else sources
    staged_rows = {s: stage_source(lake, s, staging) for s in to_stage}
    con = duckdb.connect()
    register_macros(con)
    total = assemble_table(con, staging, sources)
    root.mkdir(parents=True, exist_ok=True)
    per_kind = {
        k: int(c)
        for k, c in con.execute(
            "SELECT kind, count(*) FROM mentions GROUP BY kind ORDER BY kind"
        ).fetchall()
    }
    cover = coverage(con)
    orders = {o: write_order(con, o, root) for o in ORDERS}
    manifest = {
        "build": build_id,
        "sources": sorted(sources),
        "rows": total,
        "by_kind": per_kind,
        "groups": GROUPS,
        "block_rows": BLOCK_ROWS,
        "orders": orders,
        "restaged": sorted(staged_rows),
        "coverage": cover,
    }
    (root / "_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
    con.close()
    return manifest


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.mentions")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--lake", default="data/lake")
    b.add_argument("--out", default="data/mentions")
    b.add_argument("--build-id", default="v1")
    b.add_argument("--sources", nargs="+", required=True, help="the build's full source list")
    b.add_argument(
        "--update",
        nargs="+",
        help="re-extract only these sources (a subset of --sources); reuse the rest from cache",
    )
    args = ap.parse_args(argv)
    if args.update and not set(args.update) <= set(args.sources):
        print("--update sources must all be in --sources", file=sys.stderr)
        return 2
    m = build(Path(args.lake), list(args.sources), Path(args.out), args.build_id, args.update)
    print(json.dumps({"rows": m["rows"], "by_kind": m["by_kind"], "orders": m["orders"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
