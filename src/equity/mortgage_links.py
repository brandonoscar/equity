"""Recorded mortgages tied to parcels through the deed recorded with them: instrument_parcel
rows written beside the recorder source's own tables, every one labeled 'linked by rule'.
Exact comparisons, no AI.

    uv run python -m equity.lake_sync pull-parts wv.wood.recorder_index
    uv run python -m equity.deed_links run --source wv.wood.recorder_index     # deeds first
    uv run python -m equity.mortgage_links run --source wv.wood.recorder_index
    uv run python -m equity.mortgage_links report                              # shares only

Most county indexes print no parcel. equity.deed_links ties a deed to its parcel by the book
and page the assessment roll prints; a purchase mortgage is recorded with that deed.

Rule mortgage_link.same_day_deed, version 1 (method same_day_deed):
  * A mortgage is a current MORTGAGE or DEED_OF_TRUST of a listed recorder source that has no
    parcel of its own.
  * A deed fits it when it is a current DEED of the same source and county, recorded the same
    day, and one of its grantees has exactly the name key of one of the mortgage's borrowers.
    Name key: upper case, punctuation as spaces, words sorted, repeats dropped (as the matcher
    compares names); two or more words. A name that is also the mortgage's lender is not used.
  * The mortgage takes the deed's parcel only when exactly one deed fits, counting every deed
    of the day, tied to a parcel or not, and that deed is tied to exactly one parcel. A deed of
    several parcels says nothing about which of them the mortgage covers.
  * No link when the index prints a legal description with numbers (lot, block, section) on
    both documents and they have no number in common: another property. The check only ever
    takes a link away; evidence.legal_descriptions says what it found.

Rule mortgage_link.cited_mortgage, version 1 (method cited_document): a current assignment,
payoff, partial release, modification, extension, subordination or trustee substitution with
no parcel of its own takes the parcels of each mortgage it cites (instrument_ref). A partial
release takes one only when the mortgage has a single parcel.

evidence always holds `label` ('linked by rule'), the rule and both documents' references: the
parcel is worked out, not printed on the record, and must be shown that way. No link says
nothing about a mortgage: refinances have no deed, and names are printed in many ways. An index
without loan amounts still shows that a mortgage exists, amount unknown.

Output: data/lake/<recorder source>/instrument_parcel/mortgage_links.parquet (rewritten each
run; no rows, no file). Its own rows are never read back in: delete-and-rerun gives the same.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load
from equity.court_land import _files
from equity.deed_links import LAKE, PROVENANCE, _absent, _current, write_rows

CONFIG = "mortgage_links.yaml"
FILE = "mortgage_links.parquet"
LABEL = "linked by rule"
RULE_DEED, RULE_CITED = "mortgage_link.same_day_deed@1", "mortgage_link.cited_mortgage@1"
MORTGAGES = ("MORTGAGE", "DEED_OF_TRUST")
FOLLOWERS = ("ASSIGNMENT", "RELEASE", "PARTIAL_RELEASE", "MODIFICATION", "EXTENSION",
             "SUBORDINATION", "SUBSTITUTE_TRUSTEE")  # fmt: skip
# The same key as equity.matching.resolve's name_key: words upper-cased, sorted, unique.
KEY = """CREATE MACRO ml_key(n) AS array_to_string(list_sort(list_distinct(list_filter(
    string_split(regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+', ' ', 'g'), ' '),
    lambda w: w <> ''))), ' ');
  CREATE MACRO ml_words(d) AS list_sort(list_distinct(list_filter(string_split(
    regexp_replace(upper(coalesce(d, '')), '[^A-Z0-9]+', ' ', 'g'), ' '), lambda w: w <> '')));
  CREATE MACRO ml_numbers(d) AS list_transform(
    list_filter(ml_words(d), lambda w: regexp_matches(w, '[0-9]')), lambda w: ltrim(w, '0'));
  CREATE MACRO ml_legal(a, b) AS CASE
    WHEN len(ml_words(a)) > 0 AND ml_words(a) = ml_words(b) THEN 'same words'
    WHEN len(ml_numbers(a)) = 0 OR len(ml_numbers(b)) = 0 THEN 'not compared'
    WHEN list_has_any(ml_numbers(a), ml_numbers(b)) THEN 'share a number'
    ELSE 'no number in common' END"""


def parse(data: Mapping[str, Any]) -> tuple[str, ...]:
    got = data.get("recorders")
    if not isinstance(got, list) or not got or not all(isinstance(s, str) and s for s in got):
        raise ValueError(f"{CONFIG}: recorders must be a non-empty list of source_ids")
    if len(set(got)) != len(got):
        raise ValueError(f"{CONFIG}: a recorder is listed twice")
    return tuple(got)


@cache
def load(config_dir: Path | None = None) -> tuple[str, ...]:
    return parse(_load(CONFIG, config_dir))


def _in(values: Iterable[str]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


def prepare(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str) -> None:
    """The source's documents, names and parcels as ml_* tables, and the deeds that fit each
    mortgage (ml_fit). Raises when a finished part is not here: a missing deed would make a
    mortgage that two deeds fit look like a mortgage that one deed fits, and a missing parcel
    or citation would lose links."""
    docs = _files(lake, "instrument", [source_id])
    if not docs:
        raise RuntimeError(f"{source_id}: no instrument parts in {lake}")
    for table in ("instrument", "instrument_party", "party", "instrument_parcel",
                  "instrument_ref"):  # fmt: skip
        if absent := _absent(lake / source_id, table):
            raise RuntimeError(f"{source_id}: the {table} rows of {len(absent)} finished parts "
                               f"are not in {lake} ({absent[0]} first); pull them")  # fmt: skip
    con.execute(KEY)
    wanted = _in(("DEED", *MORTGAGES, *FOLLOWERS))
    con.execute(f"""CREATE TEMP TABLE ml_docs AS
        SELECT instrument_uid, doc_type, recorded_on, instrument_number, book, page,
               legal_desc_raw,
               {", ".join(PROVENANCE)}
        FROM {_current(con, docs)} WHERE doc_type IN {wanted}
        QUALIFY row_number() OVER (PARTITION BY instrument_uid ORDER BY retrieved_at DESC) = 1
        """)  # noqa: S608
    lots = [f for f in _files(lake, "instrument_parcel", [source_id]) if Path(f).name != FILE]
    con.execute("CREATE TEMP TABLE ml_lots (instrument_uid VARCHAR, parcel_uid VARCHAR, "
                "method VARCHAR)")  # fmt: skip
    if lots:
        con.execute(f"""INSERT INTO ml_lots
            SELECT instrument_uid, parcel_uid, min(method) FROM {_current(con, lots)}
            GROUP BY ALL""")  # noqa: S608
    ip = _current(con, _files(lake, "instrument_party", [source_id]))
    party = _current(con, _files(lake, "party", [source_id]))
    con.execute(f"""CREATE TEMP TABLE ml_names AS
        SELECT DISTINCT d.instrument_uid, d.doc_type, d.jurisdiction, d.recorded_on, ip.role,
               ml_key(p.raw_name) AS k
        FROM {ip} ip JOIN ml_docs d USING (instrument_uid)
        JOIN {party} p ON p.party_id = ip.party_id
        WHERE ip.role IN ('grantee', 'borrower', 'lender')
          AND d.doc_type IN {_in(("DEED", *MORTGAGES))}
          AND contains(ml_key(p.raw_name), ' ')""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE ml_fit AS
        SELECT DISTINCT m.instrument_uid AS mortgage_uid, d.instrument_uid AS deed_uid
        FROM ml_names m JOIN ml_names d
          ON d.jurisdiction = m.jurisdiction AND d.recorded_on = m.recorded_on AND d.k = m.k
        WHERE m.role = 'borrower' AND m.doc_type IN {_in(MORTGAGES)}
          AND d.role = 'grantee' AND d.doc_type = 'DEED'
          AND NOT EXISTS (SELECT 1 FROM ml_names x WHERE x.instrument_uid = m.instrument_uid
                          AND x.role = 'lender' AND x.k = m.k)""")  # noqa: S608
    # One deed fits, is tied to one parcel and does not describe other land.
    # ml_rule also holds mortgages with a parcel of their own, so the rule can be checked against
    # the indexes that print one; rows() leaves them out.
    con.execute("""CREATE TEMP TABLE ml_rule AS
        SELECT f.mortgage_uid, f.deed_uid, l.parcel_uid, l.method AS deed_method,
               ml_legal(m.legal_desc_raw, d.legal_desc_raw) AS legal
        FROM (SELECT mortgage_uid, min(deed_uid) AS deed_uid FROM ml_fit
              GROUP BY 1 HAVING count(*) = 1) f
        JOIN (SELECT instrument_uid, min(parcel_uid) AS parcel_uid, min(method) AS method
              FROM ml_lots GROUP BY 1 HAVING count(*) = 1) l ON l.instrument_uid = f.deed_uid
        JOIN ml_docs m ON m.instrument_uid = f.mortgage_uid
        JOIN ml_docs d ON d.instrument_uid = f.deed_uid
        WHERE ml_legal(m.legal_desc_raw, d.legal_desc_raw) <> 'no number in common'""")


def _cite(alias: str) -> str:
    return (f"{{'instrument_uid': {alias}.instrument_uid, 'number': {alias}.instrument_number, "
            f"'book': {alias}.book, 'page': {alias}.page}}")  # fmt: skip


def rows(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str) -> list[dict[str, Any]]:
    """The instrument_parcel rows both rules give for a prepared source."""
    prov = ", ".join("m." + c for c in PROVENANCE)
    got = con.execute(f"""
        SELECT m.instrument_uid, r.parcel_uid, {_cite("m")}, {_cite("d")}, r.deed_method,
               r.legal, m.recorded_on, {prov}
        FROM ml_rule r JOIN ml_docs m ON m.instrument_uid = r.mortgage_uid
        JOIN ml_docs d ON d.instrument_uid = r.deed_uid
        WHERE r.mortgage_uid NOT IN (SELECT instrument_uid FROM ml_lots)
        ORDER BY 1""").fetchall()  # noqa: S608
    out = [{"instrument_uid": uid, "parcel_uid": parcel, "method": "same_day_deed",
            "evidence": {"label": LABEL, "rule": RULE_DEED, "mortgage": mortgage, "deed": deed,
                         "deed_parcel_method": method, "recorded_on": on.isoformat(),
                         "deeds_that_fit": 1, "legal_descriptions": legal},
            **dict(zip(PROVENANCE, own, strict=True))}
           for uid, parcel, mortgage, deed, method, legal, on, *own in got]  # fmt: skip
    refs = _files(lake, "instrument_ref", [source_id])
    if not refs:
        return out
    got = con.execute(f"""
        WITH tied AS (
            SELECT mortgage_uid AS uid, parcel_uid, true AS by_rule FROM ml_rule
            WHERE mortgage_uid NOT IN (SELECT instrument_uid FROM ml_lots)
            UNION ALL SELECT l.instrument_uid, l.parcel_uid, false FROM ml_lots l
            JOIN ml_docs d USING (instrument_uid) WHERE d.doc_type IN {_in(MORTGAGES)}),
        one AS (SELECT uid, count(*) AS n FROM tied GROUP BY 1)
        SELECT m.instrument_uid, t.parcel_uid, {_cite("m")},
               list({_cite("c")} ORDER BY c.instrument_uid), bool_or(t.by_rule), {prov}
        FROM (SELECT DISTINCT from_uid, to_uid FROM {_current(con, refs)}) f
        JOIN ml_docs m ON m.instrument_uid = f.from_uid
        JOIN ml_docs c ON c.instrument_uid = f.to_uid
        JOIN tied t ON t.uid = f.to_uid JOIN one o ON o.uid = f.to_uid
        WHERE m.doc_type IN {_in(FOLLOWERS)}
          AND (m.doc_type <> 'PARTIAL_RELEASE' OR o.n = 1)
          AND m.recorded_on >= c.recorded_on
          AND m.instrument_uid NOT IN (SELECT instrument_uid FROM ml_lots)
        GROUP BY ALL ORDER BY 1, 2""").fetchall()  # noqa: S608
    return out + [
        {"instrument_uid": uid, "parcel_uid": parcel, "method": "cited_document",
         "evidence": {"label": LABEL, "rule": RULE_CITED, "document": doc, "mortgages": cited,
                      "mortgage_parcel": LABEL if by_rule else "printed in the index"},
         **dict(zip(PROVENANCE, own, strict=True))}
        for uid, parcel, doc, cited, by_rule, *own in got]  # fmt: skip


def shares(con: duckdb.DuckDBPyConnection, new: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Counts for a prepared source: documents of each kind, with a parcel before and after."""
    con.execute("CREATE OR REPLACE TEMP TABLE ml_new (instrument_uid VARCHAR)")
    if uids := sorted({str(r["instrument_uid"]) for r in new}):
        con.execute("INSERT INTO ml_new SELECT unnest(?)", [uids])
    out = {}
    for kind, n, before, added in con.execute(f"""
        SELECT CASE WHEN doc_type IN {_in(MORTGAGES)} THEN 'MORTGAGE' ELSE doc_type END, count(*),
               count(*) FILTER (instrument_uid IN (SELECT instrument_uid FROM ml_lots)),
               count(*) FILTER (instrument_uid IN (SELECT instrument_uid FROM ml_new))
        FROM ml_docs GROUP BY 1 ORDER BY 1""").fetchall():  # noqa: S608
        out[kind] = {"documents": n, "before": before, "after": before + added}
    return out


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print,
        save: bool = True) -> dict[str, dict[str, Any]]:  # fmt: skip
    listed = load()
    out: dict[str, dict[str, Any]] = {}
    for source_id in sorted(only or listed):
        if source_id not in listed:
            raise SystemExit(f"{source_id}: not in config/{CONFIG}")
        con = duckdb.connect()
        try:
            prepare(con, lake, source_id)
            new = rows(con, lake, source_id)
            out[source_id] = shares(con, new)
        finally:
            con.close()
        if save:
            write_rows(new, lake / source_id, FILE)
        parts = [f"{k} {v['before']:,} -> {v['after']:,} of {v['documents']:,}"
                 for k, v in out[source_id].items()]  # fmt: skip
        log(f"{source_id}: {len(new):,} links ({LABEL}); with a parcel: {'; '.join(parts)}")
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.mortgage_links")
    ap.add_argument("command", choices=("run", "report"),
                    help="run writes the links; report only prints the shares")  # fmt: skip
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help=f"a source_id from config/{CONFIG} (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    run(args.lake, args.source, save=args.command == "run")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
