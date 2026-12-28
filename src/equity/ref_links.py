"""ACRIS cross-references that cite an earlier document by its CRFN or its reel and page,
resolved to that document: instrument_ref rows written beside the source's own, so every
reader of references (the lien stack, holders, claim events, equity) sees them. Exact
comparisons, no AI.

    uv run python -m equity.lake_sync pull-parts ny.nyc.acris.real \
        --tables instrument instrument_parcel instrument_ref data_issue
    uv run python -m equity.ref_links run                         # both ACRIS families
    uv run python -m equity.ref_links run --source ny.nyc.acris.real
    uv run python -m equity.lake_sync push --only ny.nyc.acris.real

The ACRIS adapter turns a cross-reference that names the earlier document_id into an
instrument_ref row. One that names only the earlier document's CRFN (City Register File
Number) or its reel and page cannot be resolved inside one fetch, so the adapter keeps it as an
`unresolved_reference` data_issue (detail: document_id, ref_type, crfns, reels) for this step.
Most satisfactions and assignments cite that way, also recent ones, so until this runs the
mortgages they end or move stay open, with their first holder, in everything that reads refs.

Rule ref_link.acris_citation, version 2:
  * A citation is one CRFN, or one reel citation (year, borough, reel, page, all above zero),
    of a current `unresolved_reference` data_issue whose target_table is instrument_ref. The
    citing document is the current instrument whose uid the data_issue's document_id gives.
  * The cited document is the one current instrument of the same source with that CRFN as its
    instrument_number, or with book_type REEL, that reel as book and that page as page
    (leading zeros ignored), recorded in the borough's county (config/recorders/
    ny.nyc.acris.yaml) in the reel's year. Exactly one document must carry the key: none or
    several, no row. ACRIS gives a document a reel and page in the year it is recorded
    (1,996 of 2,000 documents with a reel checked on 2026-12-27; the other 4 carry an older
    reel and are not found here, so no wrong link comes of them).
  * It must be another document, recorded on or before the citing one.
  * A release (ref_type releases) must be recorded on every parcel the cited document is recorded on
    (instrument_parcel), alone or with the other releases and partial releases of that document
    (cited here or by document_id in the source's own rows) recorded on or before it. The
    release that completes the cover is linked, and the ones before or after it are not, so the
    document reads released from the day its last lot was (version 2: a mortgage on two lots
    satisfied by one satisfaction on each, or by a partial release on one lot and a satisfaction
    on the other; 2 of the 600 audit cases). Otherwise no row. A release on some of a blanket
    mortgage's lots, and no other, frees those lots, not the mortgage; one on none of its lots
    (a renumbered condominium lot, or a mistyped CRFN) cannot be told apart from an error.
    Checked on the 600-case audit of 2026-12-25: all 24 New York satisfactions confirmed from
    ACRIS are on every lot of their mortgage; the 3 releases of mortgages ACRIS shows still
    assigned and open are on some or none. A cited document with no parcel is not checked.
  * The row: from_uid the citing document, to_uid the cited one, the citing document's
    ref_type, method index_xref (the citation is ACRIS's own cross-reference; only the key it
    cites by is looked up). A partial_release takes the citing document's one parcel as
    scope_parcel_uid; with several parcels, no row (the adapter's rule for a citation by
    document_id). A pair the source's own instrument_ref rows already hold is not repeated.
  * Provenance is the data_issue's, which is the citing document's source record.

Output: data/lake/<source>/instrument_ref/ref_links.parquet (rewritten each run; no rows, no
file). A finished build's _counts.json counts these rows too. Run it again after each ACRIS
build: a document fetched later may be the one an earlier citation names.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import duckdb

from equity.adapters.ny.acris import instrument_uid, load_config
from equity.court_land import _files
from equity.deed_links import PROVENANCE, _current, write_batches

LAKE = Path("data/lake")
SOURCES = ("ny.nyc.acris.real", "ny.nyc.acris.personal")
TABLE = "instrument_ref"
FILE = "ref_links.parquet"
METHOD = "index_xref"
RULE_ID = "ref_link.acris_citation"
RULE_VERSION = "2"
BATCH = 200_000
OUTCOMES = ("linked", "linked_lots_together", "already_linked", "no_document",
            "several_documents", "cites_itself", "cited_is_later", "citing_not_loaded",
            "scope_ambiguous", "release_misses_lots")  # fmt: skip


def _absent(src: Path, tables: tuple[str, ...]) -> list[str]:
    """Finished parts that hold rows of one of these tables whose Parquet is not here (a fresh
    machine): a run without them would replace the stored links with fewer."""
    return [f"{t}/{m.stem}" for m in sorted((src / "_parts").glob("*.json")) for t in tables
            if json.loads(m.read_text())["counts"].get(t)
            and not (src / t / f"{m.stem}.parquet").exists()]  # fmt: skip


def _counties() -> Mapping[int, str]:
    return {int(b): fips for b, (fips, _swis) in load_config().boroughs.items()}


def resolve(lake: Path, source_id: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """The instrument_ref rows of one source (module docstring), all at once, and how each
    citation ended: {outcome: citations} over OUTCOMES."""
    tally: dict[str, int] = {}
    rows = [r for batch in links(lake, source_id, tally) for r in batch]
    return rows, tally


def links(lake: Path, source_id: str, tally: dict[str, int],
          batch: int = BATCH) -> Iterator[list[dict[str, Any]]]:  # fmt: skip
    """The instrument_ref rows of one source in batches of up to `batch`; fills `tally` with
    how each citation ended ({outcome: citations} over OUTCOMES) before the first batch.
    DuckDB here keeps to EQUITY_DUCKDB_MEMORY (default 4GB) and spills to a scratch folder."""
    src = lake / source_id
    docs, issues = _files(lake, "instrument", [source_id]), _files(lake, "data_issue", [source_id])
    if not docs:
        raise RuntimeError(f"{source_id}: no instrument parts in {lake}")
    absent = _absent(src, ("instrument", "data_issue", "instrument_parcel"))
    if absent:
        raise RuntimeError(f"{source_id}: {len(absent)} finished parts are not in {lake} "
                           f"({absent[0]} first); pull them first")  # fmt: skip
    tally.update(dict.fromkeys(OUTCOMES, 0))
    if not issues:
        return
    parcels = _files(lake, "instrument_parcel", [source_id])
    own = [f for f in _files(lake, TABLE, [source_id]) if Path(f).name != FILE]
    prefix = instrument_uid("")
    spill = tempfile.TemporaryDirectory(prefix="equity-ref-links-")
    con = duckdb.connect()
    try:
        con.execute(f"SET memory_limit = '{os.environ.get('EQUITY_DUCKDB_MEMORY', '4GB')}'")
        con.execute(f"SET temp_directory = '{Path(spill.name).as_posix()}'")
        con.execute("SET preserve_insertion_order = false")
        con.execute("CREATE MACRO rl_key(v) AS nullif(ltrim(trim(CAST(v AS VARCHAR)), '0'), '')")
        con.execute("CREATE TEMP TABLE rl_county (borough INTEGER, county VARCHAR)")
        con.executemany("INSERT INTO rl_county VALUES (?, ?)", sorted(_counties().items()))
        con.execute(f"""CREATE TEMP TABLE rl_docs AS
            SELECT instrument_uid AS uid, recorded_on, jurisdiction,
                   nullif(trim(instrument_number), '') AS number,
                   CASE WHEN upper(book_type) = 'REEL' THEN rl_key(book) END AS reel,
                   CASE WHEN upper(book_type) = 'REEL' THEN rl_key(page) END AS page
            FROM {_current(con, docs)}""")  # noqa: S608
        prov = ", ".join(PROVENANCE)
        con.execute(f"""CREATE TEMP TABLE rl_issue AS
            SELECT DISTINCT ON (doc_id, ref_type) * FROM (
                SELECT json_extract_string(detail, '$.document_id') AS doc_id,
                       json_extract_string(detail, '$.ref_type') AS ref_type,
                       json_extract(detail, '$.crfns') AS crfns,
                       json_extract(detail, '$.reels') AS reels, {prov}
                FROM {_current(con, issues)}
                WHERE issue_code = 'unresolved_reference' AND target_table = 'instrument_ref')
            WHERE doc_id IS NOT NULL AND ref_type IS NOT NULL
            ORDER BY doc_id, ref_type, source_record_id""")  # noqa: S608
        # One row per citation: its key, the citing document and the documents with that key.
        con.execute(
            """CREATE TEMP TABLE rl_cite AS
            WITH c AS (
                SELECT ? || doc_id AS from_uid, ref_type, 'crfn' AS kind,
                       trim(unnest(from_json(crfns, '["VARCHAR"]'))) AS crfn,
                       NULL::INTEGER AS year, NULL::INTEGER AS borough,
                       NULL::VARCHAR AS reel, NULL::VARCHAR AS page
                FROM rl_issue WHERE json_array_length(crfns) > 0
                UNION ALL
                SELECT ? || doc_id, ref_type, 'reel', NULL, r.year, r.borough,
                       rl_key(r.reel), rl_key(r.page)
                FROM (SELECT doc_id, ref_type, unnest(from_json(reels,
                        '[{"year":"INTEGER","borough":"INTEGER","reel":"INTEGER",
                           "page":"INTEGER"}]')) AS r
                      FROM rl_issue WHERE json_array_length(reels) > 0))
            SELECT DISTINCT c.* FROM c
            WHERE (kind = 'crfn' AND nullif(crfn, '') IS NOT NULL)
               OR (kind = 'reel' AND year > 0 AND borough > 0 AND reel IS NOT NULL
                   AND page IS NOT NULL)""",
            [prefix, prefix],
        )
        # One key per citation and per document, so a single equality join finds them:
        # 'C|<crfn>', or 'R|<county>|<year>|<reel>|<page>' (a document's year is its recording's).
        con.execute("""CREATE TEMP TABLE rl_keys AS
            SELECT 'C|' || number AS key, uid, recorded_on FROM rl_docs WHERE number IS NOT NULL
            UNION ALL
            SELECT concat_ws('|', 'R', jurisdiction, year(recorded_on), reel, page), uid,
                   recorded_on
            FROM rl_docs WHERE reel IS NOT NULL AND page IS NOT NULL
              AND recorded_on IS NOT NULL AND nullif(jurisdiction, '') IS NOT NULL""")
        con.execute("""CREATE TEMP TABLE rl_match AS
            WITH c AS (
                SELECT c.*, CASE WHEN c.kind = 'crfn' THEN 'C|' || c.crfn
                                 WHEN k.county IS NOT NULL
                                 THEN concat_ws('|', 'R', k.county, c.year, c.reel, c.page)
                            END AS key
                FROM rl_cite c LEFT JOIN rl_county k ON k.borough = c.borough)
            SELECT c.from_uid, c.ref_type, c.kind, c.key, f.recorded_on AS citing_on,
                   list(d.uid ORDER BY d.uid) FILTER (d.uid IS NOT NULL) AS cand,
                   list(d.recorded_on ORDER BY d.uid) FILTER (d.uid IS NOT NULL) AS cand_on
            FROM c
            LEFT JOIN rl_docs f ON f.uid = c.from_uid
            LEFT JOIN rl_keys d ON d.key = c.key
            GROUP BY ALL""")
        if own:
            con.execute(f"""CREATE TEMP TABLE rl_own AS SELECT DISTINCT from_uid, to_uid,
                ref_type FROM {_current(con, own)}""")  # noqa: S608
        else:
            con.execute("CREATE TEMP TABLE rl_own (from_uid VARCHAR, to_uid VARCHAR, "
                        "ref_type VARCHAR)")  # fmt: skip
        if parcels:
            con.execute(f"""CREATE TEMP TABLE rl_scope AS
                SELECT instrument_uid AS uid, min(parcel_uid) AS parcel,
                       count(DISTINCT parcel_uid) AS n
                FROM {_current(con, parcels)}
                WHERE instrument_uid IN (SELECT from_uid FROM rl_match
                                         WHERE ref_type = 'partial_release')
                GROUP BY 1""")  # noqa: S608
            # every release and partial release of one earlier document, cited by key here or
            # by document_id in the source's own rows, with its date: a release's parcels
            # against the parcels of the document it cites, alone and with the others
            con.execute("""CREATE TEMP TABLE rl_rel AS
                SELECT DISTINCT from_uid, cand[1] AS to_uid, ref_type, citing_on FROM rl_match
                WHERE ref_type IN ('releases', 'partial_release') AND len(cand) = 1
                  AND cand[1] <> from_uid AND cand_on[1] <= citing_on
                UNION
                SELECT o.from_uid, o.to_uid, o.ref_type, d.recorded_on
                FROM rl_own o JOIN rl_docs d ON d.uid = o.from_uid
                WHERE o.ref_type IN ('releases', 'partial_release')
                  AND d.recorded_on IS NOT NULL""")
            con.execute(f"""CREATE TEMP TABLE rl_lots AS
                SELECT DISTINCT instrument_uid AS uid, parcel_uid
                FROM {_current(con, parcels)}
                WHERE instrument_uid IN (SELECT from_uid FROM rl_rel UNION
                                         SELECT to_uid FROM rl_rel)""")  # noqa: S608
            con.execute("""CREATE TEMP TABLE rl_cover AS
                SELECT r.from_uid, r.to_uid
                FROM rl_rel r JOIN rl_lots t ON t.uid = r.to_uid
                LEFT JOIN rl_lots f ON f.uid = r.from_uid AND f.parcel_uid = t.parcel_uid
                WHERE r.ref_type = 'releases'
                GROUP BY ALL HAVING count(*) FILTER (f.uid IS NULL) > 0""")
            # of those, the ones that do not complete the cover: a lot is still unreleased with
            # every release and partial release of the same document recorded on or before
            # them, or every lot already was before their day
            con.execute("""CREATE TEMP TABLE rl_short AS
                WITH first AS (  -- the day each lot of a cited document was first released
                    SELECT c.to_uid, f.parcel_uid, min(c.citing_on) AS on_
                    FROM rl_rel c JOIN rl_lots f ON f.uid = c.from_uid
                    WHERE c.to_uid IN (SELECT to_uid FROM rl_cover)
                    GROUP BY ALL)
                SELECT v.from_uid, v.to_uid
                FROM rl_cover v
                JOIN rl_rel me ON me.from_uid = v.from_uid AND me.to_uid = v.to_uid
                              AND me.ref_type = 'releases'
                JOIN rl_lots t ON t.uid = v.to_uid
                LEFT JOIN first l ON l.to_uid = v.to_uid AND l.parcel_uid = t.parcel_uid
                GROUP BY ALL
                HAVING NOT bool_and(coalesce(l.on_ <= me.citing_on, false))
                    OR bool_and(coalesce(l.on_ < me.citing_on, false))""")
        else:
            con.execute("CREATE TEMP TABLE rl_scope (uid VARCHAR, parcel VARCHAR, n BIGINT)")
            con.execute("CREATE TEMP TABLE rl_cover (from_uid VARCHAR, to_uid VARCHAR)")
            con.execute("CREATE TEMP TABLE rl_short (from_uid VARCHAR, to_uid VARCHAR)")
        con.execute("""CREATE TEMP TABLE rl_out AS
            SELECT m.*, m.cand[1] AS to_uid, s.parcel AS scope,
                CASE WHEN m.citing_on IS NULL THEN 'citing_not_loaded'
                     WHEN coalesce(len(m.cand), 0) = 0 THEN 'no_document'
                     WHEN len(m.cand) > 1 THEN 'several_documents'
                     WHEN m.cand[1] = m.from_uid THEN 'cites_itself'
                     WHEN m.cand_on[1] IS NULL OR m.cand_on[1] > m.citing_on
                          THEN 'cited_is_later'
                     WHEN m.ref_type = 'partial_release' AND coalesce(s.n, 0) <> 1
                          THEN 'scope_ambiguous'
                     WHEN m.ref_type = 'releases' AND EXISTS (SELECT 1 FROM rl_short v
                          WHERE v.from_uid = m.from_uid AND v.to_uid = m.cand[1])
                          THEN 'release_misses_lots'
                     WHEN EXISTS (SELECT 1 FROM rl_own o WHERE o.from_uid = m.from_uid
                                  AND o.to_uid = m.cand[1] AND o.ref_type = m.ref_type)
                          THEN 'already_linked'
                     WHEN m.ref_type = 'releases' AND EXISTS (SELECT 1 FROM rl_cover v
                          WHERE v.from_uid = m.from_uid AND v.to_uid = m.cand[1])
                          THEN 'linked_lots_together'
                     ELSE 'linked' END AS outcome
            FROM rl_match m LEFT JOIN rl_scope s ON s.uid = m.from_uid""")
        for outcome, n in con.execute("SELECT outcome, count(*) FROM rl_out GROUP BY 1").fetchall():
            tally[outcome] = n
        prov_i = ", ".join("i." + c for c in PROVENANCE)
        cur = con.execute(
            f"""
            SELECT DISTINCT o.from_uid, o.to_uid, o.ref_type,
                   CASE WHEN o.ref_type = 'partial_release' THEN o.scope END, {prov_i}
            FROM rl_out o JOIN rl_issue i
              ON ? || i.doc_id = o.from_uid AND i.ref_type = o.ref_type
            WHERE o.outcome IN ('linked', 'linked_lots_together') ORDER BY ALL""",  # noqa: S608
            [prefix],
        )
        while got := cur.fetchmany(batch):
            yield [{"from_uid": f, "to_uid": t, "ref_type": rt, "scope_parcel_uid": scope,
                    "method": METHOD, **dict(zip(PROVENANCE, p, strict=True))}
                   for f, t, rt, scope, *p in got]  # fmt: skip
    finally:
        con.close()
        spill.cleanup()


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print) -> dict[str, int]:
    written: dict[str, int] = {}
    for source_id in sorted(only or SOURCES):
        if source_id not in SOURCES:
            raise SystemExit(f"{source_id}: not an ACRIS source ({', '.join(SOURCES)})")
        if not (lake / source_id).is_dir():
            log(f"{source_id}: not in {lake}")
            continue
        tally: dict[str, int] = {}
        written[source_id] = write_batches(links(lake, source_id, tally), lake / source_id,
                                           TABLE, FILE)  # fmt: skip
        state = "" if (lake / source_id / "_counts.json").exists() else (
            " (build not finished: run again when it is)")  # fmt: skip
        ended = ", ".join(f"{k} {v}" for k, v in tally.items() if v)
        log(f"{source_id}: {written[source_id]} references ({ended}){state}")
    return written


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.ref_links")
    ap.add_argument("command", choices=("run",))
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help=f"one of {', '.join(SOURCES)} (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    run(args.lake, args.source)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
