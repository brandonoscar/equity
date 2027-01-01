"""Recorded deeds linked to parcels by the deed book and page the parcel roll prints:
instrument_parcel rows (method book_page_xref) written beside the recorder source's own
tables, so every reader of parcel links sees them. Exact comparisons, no AI.

    uv run python -m equity.lake_sync pull-state --only nc.forsyth.recorder_index
    uv run python -m equity.lake_sync pull-parts nc.forsyth.recorder_index
    uv run python -m equity.lake_sync pull-parts nc.statewide.parcels --tables owner_snapshot
    uv run python -m equity.deed_links run                    # every recorder configured
    uv run python -m equity.deed_links run --source nc.forsyth.recorder_index
    uv run python -m equity.lake_sync push --only nc.forsyth.recorder_index

pull-state first: it brings the record of the index's finished parts. push stores the record it
finds here, so without it the stored one would be lost.

Rule deed_link.book_page, version 1 (config/deed_links.yaml):
  * A deed is a current instrument of a listed recorder source with a doc_type listed for it,
    a recording date, and a book and page that no other current document of that source and
    county has (two documents at one book and page: neither is linked).
  * A parcel reference is a current owner_snapshot row of the recorder's parcel source with a
    deed_book and a deed_page.
  * They link when the county (instrument.jurisdiction = the first five digits of parcel_uid),
    the book and the page are equal, leading zeros ignored, and the deed was recorded on or
    before the day the parcel roll was read (observed_on).
  * One row per deed and parcel. A deed of several parcels links to each. Provenance is the
    deed's; evidence names the rule, the book and page, and the parcel roll's source, source
    record and date.
  * The roll prints one deed per parcel, its latest: an earlier deed has no link here, which
    says nothing about the parcel it conveyed.

Rule deed_link.deed_number, version 1 (a recorder with `number` and `roll_book`): the clerk's
index has no book and page but numbers each document in a series per kind (Dutchess NY deed
'2022-1234'), and the roll prints that number as book and page ('22022' / '1234'). `number` is
matched on the whole instrument_number and `roll_book` on the whole deed_book; the groups they
capture stand for the book and page above. Another kind of document may carry the same number,
so only documents of the listed doc_types are looked at. Everything else is as above.

A recorder with `named: true` also needs a name in common: a deed and a parcel whose owner list
shares no word with any party of the deed are not linked, because the list printed another deed's
number. A word here has three letters or more, or two with a digit (N5); the NO_NAME words (LLC,
TRUST) are left out. evidence then holds `names_checked`.

A clerk who names the series in the book ('Deed 1559', Greenwood SC) has `book`: the group it
captures in the recorder's whole book stands for the book above, and a document of another
series ('Mortgage 1559') is not at that book.

Rule deed_link.sale_book_page, version 1 (a recorder with `sales`): a roll prints one deed per
parcel, its latest; a sales file (Florida's SDF) prints the book and page of every sale it holds
with the parcel sold. A deed takes the parcels of the sales at its book and page when it is the
only document there, as above, and was recorded in the sale's month or the SALE_MONTHS after it
(the file prints the month of the sale, not a day). A sale number the state made up for a sale
without a book is not a reference. A deed and parcel the roll already ties keep the roll's row.

Output: data/lake/<recorder source>/instrument_parcel/deed_links.parquet (rewritten each run;
no rows, no file). When the recorder's build is finished, _counts.json counts these rows, which
is how the search index learns the table is there: run this again after each build.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load
from equity.court_land import _files
from equity.schema.enums import DOC_TYPES

CONFIG = "deed_links.yaml"
LAKE = Path("data/lake")
TABLE = "instrument_parcel"
FILE = "deed_links.parquet"
METHOD = "book_page_xref"
BY_DEED = frozenset({METHOD, "assessor_deed_ref"})  # links by the deed that an owner list prints
RULE_ID = "deed_link.book_page"
NUMBER_RULE_ID = "deed_link.deed_number"
SALE_RULE_ID = "deed_link.sale_book_page"
SALE_MONTHS = 3
RULE_VERSION = "1"
NO_NAME = ("LLC", "INC", "CORP", "CORPORATION", "COMPANY", "LTD", "LLP", "THE", "AND", "TRUST",
           "TRUSTEE", "TRUSTEES", "FAMILY", "LIVING", "REVOCABLE", "IRREVOCABLE", "ESTATE",
           "REALTY", "PROPERTIES", "PROPERTY", "HOLDINGS", "ASSOCIATES")  # fmt: skip
PROVENANCE = ("source_record_id", "source_id", "jurisdiction", "record_key", "source_uri",
              "retrieved_at", "content_sha256")  # fmt: skip


@dataclass(frozen=True)
class RecorderSpec:
    parcels: str
    doc_types: tuple[str, ...]
    number: str | None = None  # regex on instrument_number: (book group)(page group)
    roll_book: str | None = None  # regex on the roll's deed_book: (book group)
    book: str | None = None  # regex on the recorder's book: (the roll's book)
    sales: str | None = None  # a sales source whose instruments carry book, page and parcels
    named: bool = False  # an owner on the list must share a word with a party of the deed

    @property
    def rule_id(self) -> str:
        return NUMBER_RULE_ID if self.number else RULE_ID


def _regex(source_id: str, d: Mapping[str, Any], key: str, groups: int) -> str | None:
    text = d.get(key)
    if text is None:
        return None
    try:
        ok = isinstance(text, str) and re.compile(text).groups == groups
    except re.error:
        ok = False
    if not ok:
        raise ValueError(f"{CONFIG}: {source_id}: {key} must be a regex with {groups} group(s)")
    return f"^(?:{text})$"


def parse(data: Mapping[str, Any]) -> dict[str, RecorderSpec]:
    recorders = data.get("recorders")
    if not isinstance(recorders, dict) or not recorders:
        raise ValueError(f"{CONFIG}: recorders must be a non-empty mapping")
    out: dict[str, RecorderSpec] = {}
    for source_id, d in recorders.items():
        if not isinstance(d, dict) or not isinstance(d.get("parcels"), str) or not d["parcels"]:
            raise ValueError(f"{CONFIG}: {source_id}: parcels must be a parcel source_id")
        types = d.get("doc_types")
        if not isinstance(types, list) or not types or not set(types) <= set(DOC_TYPES):
            raise ValueError(f"{CONFIG}: {source_id}: doc_types must be a non-empty list of "
                             "instrument doc_types")  # fmt: skip
        number, roll = _regex(source_id, d, "number", 2), _regex(source_id, d, "roll_book", 1)
        if (number is None) != (roll is None):
            raise ValueError(f"{CONFIG}: {source_id}: number and roll_book go together")
        book = _regex(source_id, d, "book", 1)
        if book and number:
            raise ValueError(f"{CONFIG}: {source_id}: book is for a recorder with books")
        sales = d.get("sales")
        if sales is not None and (not isinstance(sales, str) or not sales or number):
            raise ValueError(f"{CONFIG}: {source_id}: sales must be a sales source_id, and needs "
                             "a recorder with books and pages")  # fmt: skip
        named = d.get("named", False)
        if not isinstance(named, bool):
            raise ValueError(f"{CONFIG}: {source_id}: named must be true or false")
        out[str(source_id)] = RecorderSpec(d["parcels"], tuple(str(t) for t in types), number,
                                           roll, book, sales, named)  # fmt: skip
    return out


@cache
def load(config_dir: Path | None = None) -> dict[str, RecorderSpec]:
    return parse(_load(CONFIG, config_dir))


def _current(con: duckdb.DuckDBPyConnection, files: list[str]) -> str:
    paths = ", ".join("'" + f.replace("'", "''") + "'" for f in files)
    src = f"read_parquet([{paths}], union_by_name=true)"
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
    where = " WHERE superseded_at IS NULL" if "superseded_at" in have else ""
    return f"(SELECT * FROM {src}{where})"  # noqa: S608


def _absent(src: Path, table: str = "instrument") -> list[str]:
    """Finished parts with rows of this table that are not all here (a fresh machine): a run
    without them would replace the stored links with fewer. A large part is stored in pieces,
    <part>.parquet, <part>_1.parquet (lake.export_part), and its marker does not say in how
    many, so the rows are counted."""
    want = {m.stem: n for m in sorted((src / "_parts").glob("*.json"))
            if (n := json.loads(m.read_text())["counts"].get(table))}  # fmt: skip
    here = sorted(p.as_posix() for p in (src / table).glob("*.parquet"))
    have: dict[str, int] = {}
    if want and here:
        with duckdb.connect() as con:
            for name, n in con.execute(
                    "SELECT file_name, num_rows FROM parquet_file_metadata(?)", [here]
            ).fetchall():  # fmt: skip
                stem = Path(name).stem
                part = stem if stem in want else re.sub(r"_\d+$", "", stem)
                have[part] = have.get(part, 0) + n
    return [part for part, n in want.items() if have.get(part, 0) < n]


def links(lake: Path, source_id: str, spec: RecorderSpec) -> list[dict[str, Any]]:
    """The instrument_parcel rows of one recorder source (module docstring). Raises when the
    parcel source holds no deed reference for the recorder's county: that is parcel data not
    downloaded here, or built before the reference was read, not a county without links."""
    docs, owners = _files(lake, "instrument", [source_id]), _files(lake, "owner_snapshot",
                                                                   [spec.parcels])  # fmt: skip
    if not docs:
        raise RuntimeError(f"{source_id}: no instrument parts in {lake}")
    absent = _absent(lake / source_id)
    if absent:
        raise RuntimeError(f"{source_id}: {len(absent)} finished parts are not in {lake} "
                           f"({absent[0]} first); pull them first")  # fmt: skip
    if not owners:
        raise RuntimeError(f"{spec.parcels}: no owner_snapshot parts in {lake}; pull them first")
    absent = _absent(lake / spec.parcels, "owner_snapshot")
    if absent:
        raise RuntimeError(f"{spec.parcels}: {len(absent)} finished parts are not in {lake} "
                           f"({absent[0]} first); pull them first")  # fmt: skip
    bk, pg, roll_bk, wanted = "book", "page", "deed_book", "true"
    if spec.number and spec.roll_book:
        number, roll = (r.replace("'", "''") for r in (spec.number, spec.roll_book))
        bk, pg = (f"regexp_extract(trim(instrument_number), '{number}', {i})" for i in (1, 2))
        roll_bk = f"regexp_extract(trim(deed_book), '{roll}', 1)"
        wanted = "doc_type IN (SELECT unnest(?))"
    if spec.book:
        bk = "regexp_extract(trim(book), '{}', 1)".format(spec.book.replace("'", "''"))
    con = duckdb.connect()
    try:
        con.execute("CREATE MACRO dl_ref(v) AS nullif(ltrim(trim(v), '0'), '')")
        listed = [list(spec.doc_types)] if spec.number else []
        con.execute(
            f"""CREATE TEMP TABLE dl_docs AS
            SELECT instrument_uid, doc_type, recorded_on, {", ".join(PROVENANCE)},
                   dl_ref({bk}) AS bk, dl_ref({pg}) AS pg,
                   count(*) OVER (PARTITION BY jurisdiction, dl_ref({bk}), dl_ref({pg})) AS n
            FROM {_current(con, docs)}
            WHERE dl_ref({bk}) IS NOT NULL AND dl_ref({pg}) IS NOT NULL
              AND {wanted}""",  # noqa: S608
            listed,
        )
        con.execute(f"""CREATE TEMP TABLE dl_refs AS
            SELECT parcel_uid, left(parcel_uid, 5) AS county, dl_ref({roll_bk}) AS bk,
                   dl_ref(deed_page) AS pg, min(source_record_id) AS roll_record,
                   min(observed_on) AS observed_on
            FROM {_current(con, owners)}
            WHERE left(parcel_uid, 5) IN (SELECT DISTINCT jurisdiction FROM dl_docs)
              AND dl_ref({roll_bk}) IS NOT NULL AND dl_ref(deed_page) IS NOT NULL
            GROUP BY ALL""")  # noqa: S608
        missing = con.execute("""SELECT DISTINCT jurisdiction FROM dl_docs
            WHERE jurisdiction NOT IN (SELECT county FROM dl_refs) ORDER BY 1""").fetchall()
        if missing:
            raise RuntimeError(f"{source_id}: {spec.parcels} here has no deed reference for "
                               f"county {', '.join(m[0] for m in missing)}")  # fmt: skip
        prov = ", ".join("d." + c for c in PROVENANCE)
        sql = f"""
            SELECT d.instrument_uid, r.parcel_uid, d.bk, d.pg, r.roll_record,
                   min(r.observed_on) AS observed_on, {prov}
            FROM dl_docs d JOIN dl_refs r
              ON r.county = d.jurisdiction AND r.bk = d.bk AND r.pg = d.pg
            WHERE d.n = 1 AND d.doc_type IN (SELECT unnest(?)) AND d.recorded_on <= r.observed_on
            GROUP BY ALL ORDER BY ALL"""  # noqa: S608
        got = con.execute(sql, [list(spec.doc_types)]).fetchall()
        if spec.named:
            strangers = _strangers(con, lake, source_id, spec, [(g[0], g[1]) for g in got])
            got = [g for g in got if (g[0], g[1]) not in strangers]
        sold = _sales(con, lake, source_id, spec) if spec.sales else []
    finally:
        con.close()
    rows = [{"instrument_uid": uid, "parcel_uid": parcel, "method": METHOD,
             "evidence": {"rule": f"{spec.rule_id}@{RULE_VERSION}", "book": book, "page": page,
                          "parcel_source_id": spec.parcels, "parcel_source_record_id": record,
                          "parcel_observed_on": seen.isoformat(),
                          **({"names_checked": True} if spec.named else {})},
             **dict(zip(PROVENANCE, own, strict=True))}
            for uid, parcel, book, page, record, seen, *own in got]  # fmt: skip
    tied = {(r["instrument_uid"], r["parcel_uid"]) for r in rows}
    return rows + [r for r in sold if (r["instrument_uid"], r["parcel_uid"]) not in tied]


def _strangers(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str, spec: RecorderSpec,
               pairs: list[tuple[str, str]]) -> set[tuple[str, str]]:  # fmt: skip
    """The (deed, parcel) pairs whose owner list shares no name word with the deed (docstring).
    Raises when the names are not here: without them every pair would look like strangers."""
    need = [(source_id, "instrument_party"), (source_id, "party"), (spec.parcels, "party")]
    for src, table in need:
        if not _files(lake, table, [src]) or _absent(lake / src, table):
            raise RuntimeError(f"{src}: {table} parts are missing in {lake}; pull them first")

    def t(src: str, table: str) -> str:
        return _current(con, _files(lake, table, [src]))

    con.execute("CREATE TEMP TABLE dl_pair (uid VARCHAR, parcel_uid VARCHAR)")
    con.execute("INSERT INTO dl_pair SELECT unnest(?), unnest(?)",
                [[u for u, _ in pairs], [p for _, p in pairs]])  # fmt: skip
    con.execute("""CREATE MACRO dl_words(n) AS list_filter(string_split_regex(
        regexp_replace(upper(n), '[''.\u2019]', '', 'g'), '[^A-Z0-9]+'),
        lambda w: regexp_matches(w, '^(.{3,}|.[0-9]|[0-9].)$')
            AND NOT list_contains(getvariable('dl_no_name'), w))""")
    con.execute("SET VARIABLE dl_no_name = ?", [list(NO_NAME)])
    got = con.execute(f"""
        WITH deed AS (SELECT DISTINCT ip.instrument_uid AS uid, unnest(dl_words(p.raw_name)) AS w
            FROM {t(source_id, "instrument_party")} ip
            JOIN {t(source_id, "party")} p USING (party_id)
            WHERE ip.instrument_uid IN (SELECT uid FROM dl_pair)),
        roll AS (SELECT DISTINCT o.parcel_uid, unnest(dl_words(p.raw_name)) AS w
            FROM {t(spec.parcels, "owner_snapshot")} o
            JOIN {t(spec.parcels, "party")} p USING (party_id)
            WHERE o.parcel_uid IN (SELECT parcel_uid FROM dl_pair))
        SELECT uid, parcel_uid FROM dl_pair
        ANTI JOIN (SELECT DISTINCT d.uid, r.parcel_uid FROM dl_pair x
                   JOIN deed d ON d.uid = x.uid
                   JOIN roll r ON r.parcel_uid = x.parcel_uid AND r.w = d.w) s
        USING (uid, parcel_uid)""")  # noqa: S608
    return set(got.fetchall())


def _sales(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str,
           spec: RecorderSpec) -> list[dict[str, Any]]:  # fmt: skip
    """Rule deed_link.sale_book_page over dl_docs. Raises like links() when the sales source has
    no book and page for the recorder's county here."""
    sales = str(spec.sales)
    docs, lots = (_files(lake, t, [sales]) for t in ("instrument", TABLE))
    if not docs or not lots:
        raise RuntimeError(f"{sales}: no instrument or {TABLE} parts in {lake}; pull them first")
    con.execute(f"""CREATE TEMP TABLE dl_sales AS
        SELECT s.jurisdiction, dl_ref(s.book) AS bk, dl_ref(s.page) AS pg, s.recorded_on AS month,
               l.parcel_uid, min(s.source_record_id) AS record
        FROM {_current(con, docs)} s JOIN {_current(con, lots)} l
          ON l.instrument_uid = s.instrument_uid AND left(l.parcel_uid, 5) = s.jurisdiction
        WHERE s.jurisdiction IN (SELECT DISTINCT jurisdiction FROM dl_docs)
          AND dl_ref(s.book) IS NOT NULL AND dl_ref(s.page) IS NOT NULL
        GROUP BY ALL""")  # noqa: S608
    missing = con.execute("""SELECT DISTINCT jurisdiction FROM dl_docs
        WHERE jurisdiction NOT IN (SELECT jurisdiction FROM dl_sales) ORDER BY 1""").fetchall()
    if missing:
        raise RuntimeError(f"{source_id}: {sales} here has no book and page for county "
                           f"{', '.join(m[0] for m in missing)}")  # fmt: skip
    prov = ", ".join("d." + c for c in PROVENANCE)
    sql = f"""
        SELECT d.instrument_uid, s.parcel_uid, d.bk, d.pg, min(s.record), min(s.month), {prov}
        FROM dl_docs d JOIN dl_sales s
          ON s.jurisdiction = d.jurisdiction AND s.bk = d.bk AND s.pg = d.pg
        WHERE d.n = 1 AND d.doc_type IN (SELECT unnest(?)) AND d.recorded_on >= s.month
          AND d.recorded_on < s.month + to_months({SALE_MONTHS + 1})
        GROUP BY ALL ORDER BY ALL"""  # noqa: S608
    got = con.execute(sql, [list(spec.doc_types)]).fetchall()
    return [{"instrument_uid": uid, "parcel_uid": parcel, "method": METHOD,
             "evidence": {"rule": f"{SALE_RULE_ID}@{RULE_VERSION}", "book": book, "page": page,
                          "sales_source_id": sales, "sale_source_record_id": record,
                          "sale_month": month.isoformat()[:7]},
             **dict(zip(PROVENANCE, own, strict=True))}
            for uid, parcel, book, page, record, month, *own in got]  # fmt: skip


def _rows(file: Path) -> int:
    if not file.exists():
        return 0
    # Its own connection: one row read on duckdb's shared one leaves it busy for everyone else.
    with duckdb.connect() as con:
        row = con.execute("SELECT count(*) FROM read_parquet(?)", [file.as_posix()]).fetchone()
    return int(row[0]) if row else 0


def write(rows: list[dict[str, Any]], src: Path) -> int:
    return write_rows(rows, src, FILE)


def write_rows(rows: list[dict[str, Any]], src: Path, file: str) -> int:
    """Check the rows against the schema (a migrated scratch database), write them as one
    zstd Parquet file in place of an earlier run's, and count them in a finished build's
    _counts.json, with the rows of the other link files beside it (count_links). No rows: no
    file."""
    return write_batches([rows], src, TABLE, file)


def write_batches(batches: Iterable[list[dict[str, Any]]], src: Path, table: str,
                  file: str) -> int:  # fmt: skip
    """write() for rows that come in batches (equity.ref_links: millions of references), into
    src/<table>/<file>. Each batch is loaded on its own into a scratch database on disk, so a
    large output never sits in memory whole."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import system_clock
    from equity.schema.migrate import migrate

    out = src / table / file
    n = 0
    with tempfile.TemporaryDirectory(prefix="equity-links-") as tmp:
        con = duckdb.connect(str(Path(tmp) / "w.duckdb"))
        try:
            con.execute(f"SET memory_limit = '{os.environ.get('EQUITY_DUCKDB_MEMORY', '4GB')}'")
            migrate(con, system_clock)
            for rows in batches:
                if rows:
                    load_bulk(con, table, rows, system_clock)
                    n += len(rows)
            if n:
                out.parent.mkdir(parents=True, exist_ok=True)
                part = out.with_suffix(".parquet.tmp")
                con.execute(f"COPY (SELECT * FROM {table} ORDER BY row_id) TO "  # noqa: S608
                            f"'{part.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
                part.replace(out)
            else:
                out.unlink(missing_ok=True)
        finally:
            con.close()
    count_links(src, table)
    return n


def count_links(src: Path, table: str) -> None:
    """A finished build's _counts.json counts the rows of the link builders' files (deed_links,
    equity.mortgage_links, equity.county_guides, equity.ref_links) with its own parts'. Without the
    parts' markers here (pull-parts alone does not bring them) nothing says how many rows of a
    counted table are the build's own: left as it is. A large part is stored in pieces,
    <part>.parquet, <part>_1.parquet (lake.export_part), which its marker counts already."""
    counts_path, markers = src / "_counts.json", list((src / "_parts").glob("*.json"))
    if not counts_path.exists():
        return
    counts, parts = json.loads(counts_path.read_text()), {m.stem for m in markers}
    if not markers and table in counts:
        return
    counts[table] = sum(json.loads(m.read_text())["counts"].get(table, 0) for m in markers) + sum(
        _rows(p) for p in (src / table).glob("*_*.parquet")
        if p.stem not in parts and re.sub(r"_\d+$", "", p.stem) not in parts)  # fmt: skip
    if not counts[table]:
        del counts[table]
    counts_path.write_text(json.dumps(counts, indent=2, sort_keys=True))


def _keep_once(src: Path) -> None:
    """Take the pairs of our file out of equity.county_guides', which leaves them out itself when
    it runs after this: one row per document and parcel, whichever ran last."""
    mine, other = (src / TABLE / f for f in (FILE, "county_guides.parquet"))
    if not (mine.exists() and other.exists()):
        return
    part = other.with_suffix(".parquet.tmp")
    with duckdb.connect() as con:
        ours, theirs = (f"read_parquet('{p.as_posix()}')" for p in (mine, other))
        con.execute(f"""CREATE TEMP TABLE kept AS SELECT o.* FROM {theirs} o
            ANTI JOIN {ours} m USING (instrument_uid, parcel_uid)""")  # noqa: S608
        left = con.execute("SELECT count(*) FROM kept").fetchall()[0][0]
        con.execute(f"COPY (SELECT * FROM kept ORDER BY row_id) TO '{part.as_posix()}' "  # noqa: S608
                    "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    if left:
        part.replace(other)
    else:
        part.unlink()
        other.unlink()
    count_links(src, TABLE)


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print) -> dict[str, int]:
    specs = load()
    written: dict[str, int] = {}
    for source_id in sorted(only or specs):
        if source_id not in specs:
            raise SystemExit(f"{source_id}: not in config/{CONFIG}")
        rows = links(lake, source_id, specs[source_id])
        written[source_id] = write(rows, lake / source_id)
        _keep_once(lake / source_id)
        deeds, parcels = ({r[k] for r in rows} for k in ("instrument_uid", "parcel_uid"))
        state = "" if (lake / source_id / "_counts.json").exists() else (
            " (build not finished: run again when it is)")  # fmt: skip
        log(f"{source_id}: {len(rows)} links, {len(deeds)} deeds, {len(parcels)} parcels{state}")
    return written


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.deed_links")
    ap.add_argument("command", choices=("run",))
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help="a source_id from config/deed_links.yaml (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    run(args.lake, args.source)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
