"""Releases that cite the instrument they release by recording number or book/page, resolved
to that instrument's uid (exact rules, no AI).

A recorded release usually names the mortgage (or lien) it satisfies. Some sources give that
as the cited document's own id, which adapters turn into instrument_ref rows directly. Others
give only a number the recorder printed on the cited document:

  legal_instrument_number  a RELEASE whose legal-description text is nothing but
                           citations, one being a clerk or instrument number ("CLK#
                           2026160436", "INST # 2007490779", "INSTRUMENT NO.: 2020438875",
                           "CLERK # 0000463119"; Florida OR indexes put the citation in that
                           column)
  legal_book_page          the same, a citation being an official-records book and page
                           ("OR BK 11466 PG 1698", "OR 1077 PG 1424", "BK 9/PG 9", a page
                           range "PG 12-14" cites its first page)
  reference_crfn           an `unresolved_reference` data_issue (ACRIS) naming the cited
                           document's CRFN
  reference_reel_page      the same naming a pre-2003 reel and page (year, borough, reel,
                           page)

A citation resolves to an instrument of the SAME source when exactly one matches:
  number      instrument_number equal once spaces and leading zeros are dropped (0000463119 =
              463119), in the citing release's jurisdiction (reference_crfn: anywhere in the
              source; a CRFN is unique city-wide)
  book/page   book and page equal once leading zeros are dropped, in the release's
              jurisdiction
  reel/page   book (the reel) and page equal, in the borough's county (ACRIS config
              `boroughs`), recorded in the reference's year (a reel and page recur across
              years, so the year must agree; a reference without a year never resolves)
A citation matching no instrument names one outside the loaded records (out of window); one
matching several is ambiguous; neither gives a row, and a release never resolves to itself.
Legal text that is anything more than citations (a lot and block, "ETC", a case number) is
not read. Date order is not checked here: a release recorded before what it cites is
reported downstream (lien_status release_problem), as for any other reference.

Only full releases are resolved (ref_type 'releases': a RELEASE document, or a data_issue
whose ref_type is 'releases'). A partial release closes nothing on its own and its
reference holds only for the lots it names, which a resolved row could not carry, so
PARTIAL_RELEASE citations are left as they are.

Inputs are two relations the caller names: instruments (source_id, instrument_uid,
source_record_id, doc_type, instrument_number, book, page, jurisdiction, recorded_on,
legal_desc_raw) and data issues (source_id, source_record_id, issue_code, detail). Output:
a temp table (source_id, from_uid, to_uid, ref_type, method), one row per resolved pair.
"""

from __future__ import annotations

from functools import cache

import duckdb

RESOLVED_REF_TYPES = ("releases",)
CITING_DOC_TYPES = {"RELEASE": "releases"}
METHODS = ("legal_instrument_number", "legal_book_page", "reference_crfn",
           "reference_reel_page")  # fmt: skip

# Regular expressions (RE2) over the legal text, upper-cased with runs of white space made one
# space. NUMBER_RE and BOOK_PAGE_RE each capture what a citation names; a text is read only
# when CITATIONS_RE matches all of it.
NUMBER_RE = (r"(?:CLK|CLERK|INST|INSTR|INSTRU|INSTRUMENT|DOC|CFN)\.?"
             r"(?: ?(?:#|NO\.?:?|NUMBER))? ?#? ?([0-9]+)")  # fmt: skip
BOOK_PAGE_RE = (r"(?:O\.? ?R\.?|BK|BOOK)(?: (?:BK|BOOK))?\.? ?#? ?([0-9]+) ?/? ?"
                r"(?:PG|PGS|PAGE|PAGES)\.? ?#? ?([0-9]+)(?: ?- ?[0-9]+)?")  # fmt: skip
_ONE = f"(?:{BOOK_PAGE_RE}|{NUMBER_RE})"
CITATIONS_RE = f"{_ONE}(?:(?: ?[,;&]| AND)? ?{_ONE})*"


def _sql_str(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


@cache
def acris_boroughs() -> tuple[tuple[int, str], ...]:
    """ACRIS borough code -> county FIPS (config/recorders/ny.nyc.acris.yaml)."""
    from equity.adapters.ny.acris import load_config

    return tuple(sorted((int(b), fips) for b, (fips, _swis) in load_config().boroughs.items()))


def sql(inst: str, issues: str, out: str = "citation_refs",
        boroughs: tuple[tuple[int, str], ...] | None = None) -> str:  # fmt: skip
    """SQL creating temp table `out` (and `out`_stats) from the two input relations."""
    bmap = boroughs if boroughs is not None else acris_boroughs()
    bvalues = ", ".join(f"({b}, {_sql_str(f)})" for b, f in bmap) or "(NULL, NULL)"
    citing = " ".join(f"WHEN {_sql_str(d)} THEN {_sql_str(r)}"
                      for d, r in CITING_DOC_TYPES.items())  # fmt: skip
    kinds = ", ".join(_sql_str(r) for r in RESOLVED_REF_TYPES)
    docs = ", ".join(_sql_str(d) for d in CITING_DOC_TYPES)
    return f"""
CREATE OR REPLACE TEMP TABLE {out}_raw AS
WITH legal AS (
    SELECT source_id, jurisdiction, instrument_uid AS from_uid,
           CASE doc_type {citing} END AS ref_type,
           trim(regexp_replace(upper(legal_desc_raw), '\\s+', ' ', 'g')) AS txt
    FROM {inst}
    WHERE doc_type IN ({docs}) AND legal_desc_raw IS NOT NULL
), read AS (
    SELECT * FROM legal WHERE regexp_full_match(txt, {_sql_str(CITATIONS_RE)})
), issue AS (
    SELECT i.source_id, i.jurisdiction, i.instrument_uid AS from_uid,
           x.detail->>'ref_type' AS ref_type, x.detail
    FROM (SELECT source_id, source_record_id, CAST(detail AS JSON) AS detail FROM {issues}
          WHERE issue_code = 'unresolved_reference') x
    JOIN (SELECT DISTINCT source_id, source_record_id, instrument_uid, jurisdiction
          FROM {inst} WHERE source_record_id IS NOT NULL) i
      ON i.source_id = x.source_id AND i.source_record_id = x.source_record_id
    WHERE x.detail->>'ref_type' IN ({kinds})
)
SELECT source_id, jurisdiction, from_uid, ref_type, 'legal_instrument_number' AS method,
       ltrim(n, '0') AS num, NULL::VARCHAR AS book, NULL::VARCHAR AS page,
       NULL::INTEGER AS yr, false AS anywhere
FROM (SELECT *, unnest(regexp_extract_all(txt, {_sql_str(NUMBER_RE)}, 1)) AS n FROM read)
UNION ALL
SELECT source_id, jurisdiction, from_uid, ref_type, 'legal_book_page', NULL,
       ltrim(b, '0'), ltrim(p, '0'), NULL, false
FROM (SELECT *, unnest(regexp_extract_all(txt, {_sql_str(BOOK_PAGE_RE)}, 1)) AS b,
             unnest(regexp_extract_all(txt, {_sql_str(BOOK_PAGE_RE)}, 2)) AS p FROM read)
UNION ALL
SELECT source_id, jurisdiction, from_uid, ref_type, 'reference_crfn', ltrim(trim(c), '0'),
       NULL, NULL, NULL, true
FROM (SELECT *, unnest(from_json(detail->'crfns', '["VARCHAR"]')) AS c FROM issue)
WHERE regexp_full_match(trim(c), '[0-9]+')
UNION ALL
SELECT r.source_id, b.fips, r.from_uid, r.ref_type, 'reference_reel_page', NULL,
       CAST(r.reel.reel AS VARCHAR), CAST(r.reel.page AS VARCHAR), r.reel.year, false
FROM (SELECT *, unnest(from_json(detail->'reels',
        '[{{"year": "INTEGER", "borough": "INTEGER", "reel": "INTEGER", "page": "INTEGER"}}]'))
        AS reel FROM issue) r
JOIN (VALUES {bvalues}) b(borough, fips) ON b.borough = r.reel.borough
WHERE r.reel.year > 0 AND r.reel.reel > 0 AND r.reel.page > 0;
CREATE OR REPLACE TEMP TABLE {out}_cite AS
SELECT row_number() OVER () AS cid, * FROM (SELECT DISTINCT * FROM {out}_raw)
WHERE coalesce(num, '') <> '' OR (coalesce(book, '') <> '' AND coalesce(page, '') <> '');
CREATE OR REPLACE TEMP TABLE {out}_target AS
SELECT DISTINCT source_id, jurisdiction, instrument_uid, year(recorded_on) AS yr,
       nullif(ltrim(trim(instrument_number), '0'), '') AS num,
       nullif(ltrim(trim(book), '0'), '') AS book,
       nullif(ltrim(trim(page), '0'), '') AS page
FROM {inst};
CREATE OR REPLACE TEMP TABLE {out}_hit AS
SELECT DISTINCT c.cid, t.instrument_uid AS to_uid
FROM {out}_cite c JOIN {out}_target t ON t.source_id = c.source_id AND t.num = c.num
WHERE c.num IS NOT NULL AND t.instrument_uid <> c.from_uid
  AND (c.anywhere OR t.jurisdiction IS NOT DISTINCT FROM c.jurisdiction)
UNION
SELECT DISTINCT c.cid, t.instrument_uid
FROM {out}_cite c JOIN {out}_target t
  ON t.source_id = c.source_id AND t.book = c.book AND t.page = c.page
WHERE c.num IS NULL AND t.instrument_uid <> c.from_uid
  AND t.jurisdiction IS NOT DISTINCT FROM c.jurisdiction
  AND (c.yr IS NULL OR t.yr = c.yr);
CREATE OR REPLACE TEMP TABLE {out}_n AS
SELECT cid, count(*) AS n, any_value(to_uid) AS to_uid FROM {out}_hit GROUP BY cid;
CREATE OR REPLACE TEMP TABLE {out}_stats AS
SELECT c.method, count(*) AS citations, count(*) FILTER (WHERE h.n = 1) AS resolved,
       count(*) FILTER (WHERE h.n > 1) AS ambiguous,
       count(*) FILTER (WHERE h.n IS NULL) AS not_in_data
FROM {out}_cite c LEFT JOIN {out}_n h USING (cid)
GROUP BY 1 ORDER BY 1;
CREATE OR REPLACE TEMP TABLE {out} AS
SELECT c.source_id, c.from_uid, h.to_uid, c.ref_type, min(c.method) AS method
FROM {out}_cite c JOIN {out}_n h USING (cid)
WHERE h.n = 1
GROUP BY ALL ORDER BY ALL;
DROP TABLE {out}_raw;
DROP TABLE {out}_cite;
DROP TABLE {out}_target;
DROP TABLE {out}_hit;
DROP TABLE {out}_n;
"""  # noqa: S608


def resolve(con: duckdb.DuckDBPyConnection, inst: str, issues: str,
            out: str = "citation_refs") -> None:  # fmt: skip
    """Build temp tables `out` (resolved pairs) and `out`_stats (per method: citations,
    resolved, ambiguous, not_in_data) from the instrument and data-issue relations."""
    con.execute(sql(inst, issues, out))


def stats(con: duckdb.DuckDBPyConnection,
          out: str = "citation_refs") -> dict[str, dict[str, int]]:  # fmt: skip
    rows = con.execute(f"SELECT * FROM {out}_stats").fetchall()  # noqa: S608
    return {str(r[0]): {"citations": int(r[1]), "resolved": int(r[2]), "ambiguous": int(r[3]),
                        "not_in_data": int(r[4])} for r in rows}  # fmt: skip
