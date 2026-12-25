"""What happened to a claim after it arose: released, assigned or renewed. Exact rules, no AI.

One place reads every stored statement that a judgment or recorded lien was paid, vacated,
sold or renewed, so the action gate (equity.matching.gate) and the derived facts
(equity.matching.derived_facts) agree. Each row of the result is one statement:

    uid      the claim (judgment_uid, or the instrument_uid of a recorded lien)
    kind     released  the record says it was satisfied, released or vacated
             assigned  sold or transferred to a new holder
             renewed   renewed or revived: its life was extended
    basis    docket    the court's own record says so (judgment_event, clock_event, a
                       judgment_lien_filing in the court)
             recorded  a recorded document says so (instrument_ref, a citation in a recorded
                       document's index text, a land-records judgment_lien_filing, or a lien
                       list's '(satisfied)' mark)
    event_on the date of the statement (NULL when the record gives none)
    origin   the table it came from (judgment_event, judgment_lien_filing, clock_event,
             instrument_ref, citation, doc_type_raw, docket_entry)
    from_uid the recorded document that says so (instrument_ref and citations), else NULL

From each table:
    judgment_event        satisfied, vacated -> released; assigned -> assigned;
                          renewed, revived -> renewed (partial_satisfaction is not a release)
    docket_entry          a court that posts each paper alone (PAPER_EVENTS): its satisfaction
                          -> released, its renewal -> renewed, joined by case number
    judgment_lien_filing  satisfaction, release, vacated -> released; assignment -> assigned;
                          renewal, revival -> renewed (basis by venue: court -> docket)
    clock_event           renewal_granted, revived -> renewed
    instrument_ref        releases -> released; assigns -> assigned
    citations             a recorded document whose index text cites an earlier record of the
                          same source by book and page or by instrument number
                          (config/claim_citations.yaml: which sources, which patterns, and
                          which doc types release or assign what they cite); the cited record
                          must be in the loaded data and recorded on or before the citing one
    doc_type_raw          a lien list's row marked '(satisfied)' (equity.adapters.liens) ->
                          released, no date

Nothing here says a claim is still owed: a claim with no statement may simply have one that
is not loaded.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load

CONFIG = "claim_citations.yaml"
V = "VARCHAR"
EVENT_COLS = {"judgment_uid": V, "event": V, "event_date": "DATE"}
FILING_COLS = {"judgment_uid": V, "venue": V, "filing_kind": V, "filed_on": "DATE",
               "instrument_uid": V}  # fmt: skip
CLOCK_COLS = {"judgment_uid": V, "event": V, "event_date": "DATE"}
REF_COLS = {"from_uid": V, "to_uid": V, "ref_type": V}
INST_COLS = {"instrument_uid": V, "source_id": V, "doc_type": V, "doc_type_raw": V,
             "recorded_on": "DATE", "instrument_number": V, "book": V, "page": V,
             "legal_desc_raw": V}  # fmt: skip

# judgment_event / judgment_lien_filing / clock_event values -> kind.
JUDGMENT_EVENTS = {"satisfied": "released", "vacated": "released", "assigned": "assigned",
                   "renewed": "renewed", "revived": "renewed"}  # fmt: skip
FILING_KINDS = {"satisfaction": "released", "release": "released", "vacated": "released",
                "assignment": "assigned", "renewal": "renewed", "revival": "renewed"}  # fmt: skip
CLOCK_EVENTS = {"renewal_granted": "renewed", "revived": "renewed"}
REF_TYPES = {"releases": "released", "assigns": "assigned"}
# Courts that post each paper of a case on its own, on its day: the paper that satisfies or renews
# a judgment is a docket line of the case, stored apart from the judgment. {source: {text: event}}
PAPER_EVENTS = {
    "ut.courts.judgment_documents": {
        "Satisfaction of judgment": "satisfied", "Renewal of judgment": "renewed",
    },
}  # fmt: skip
CITE_REF_TYPES = frozenset({"releases", "partial_release", "assigns"})
CITE_FIELDS = frozenset({"legal_desc_raw"})


@dataclass(frozen=True)
class Citation:
    """How one source's recorded documents cite earlier records (config/claim_citations.yaml)."""

    field: str
    book_page: str | None
    instrument: str | None
    ref_types: dict[str, str]


def paper_events(con: duckdb.DuckDBPyConnection, name: str, lake: Path,
                 sources: list[str]) -> None:  # fmt: skip
    """Create temp table `name` (judgment_uid, event, event_date): the papers of PAPER_EVENTS
    joined to the judgment of the same source, court and case number, entered no later than the
    paper. A case with two judgments in the source is left alone: the paper does not say which."""
    from equity.matching.resolve import _view

    srcs = sorted(set(sources) & set(PAPER_EVENTS))
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE {name}"
        " (judgment_uid VARCHAR, event VARCHAR, event_date DATE)"
    )
    if not srcs:
        return
    v = "VARCHAR"
    _view(con, name + "_line", lake, srcs, "docket_entry",
          {"case_uid": v, "source_id": v, "entry_date": "DATE", "text": v})  # fmt: skip
    _view(con, name + "_case", lake, srcs, "court_case",
          {"case_uid": v, "source_id": v, "court_id": v, "case_number_norm": v})  # fmt: skip
    _view(con, name + "_judg", lake, srcs, "judgment",
          {"judgment_uid": v, "case_uid": v, "source_id": v, "entered_on": "DATE"})  # fmt: skip
    con.execute(f"CREATE OR REPLACE TEMP TABLE {name}_text (source_id {v}, text {v}, event {v})")
    con.executemany(f"INSERT INTO {name}_text VALUES (?, ?, ?)",  # noqa: S608
                    [(s, t, e) for s in srcs for t, e in PAPER_EVENTS[s].items()])  # fmt: skip
    con.execute(f"""
        INSERT INTO {name}
        WITH j AS (
            SELECT c.source_id, c.court_id, c.case_number_norm,
                   min(j.judgment_uid) AS judgment_uid, min(j.entered_on) AS entered_on
            FROM {name}_judg j JOIN {name}_case c USING (case_uid, source_id)
            WHERE c.case_number_norm IS NOT NULL
            GROUP BY 1, 2, 3 HAVING count(DISTINCT j.judgment_uid) = 1
        )
        SELECT DISTINCT j.judgment_uid, k.event, l.entry_date
        FROM {name}_line l
        JOIN {name}_text k ON k.source_id = l.source_id AND k.text = l.text
        JOIN {name}_case c ON c.case_uid = l.case_uid AND c.source_id = l.source_id
        JOIN j ON j.source_id = c.source_id AND j.court_id IS NOT DISTINCT FROM c.court_id
             AND j.case_number_norm = c.case_number_norm AND l.entry_date >= j.entered_on
    """)  # noqa: S608 - names are this module's own


def citations(config_dir: Path | None = None) -> dict[str, Citation]:
    """source_id -> its citation rule, checked."""
    import re

    data = _load(CONFIG, config_dir).get("sources") or {}
    out: dict[str, Citation] = {}
    for sid, spec in sorted(data.items()):
        field = str(spec.get("field", "legal_desc_raw"))
        refs = {str(k): str(v) for k, v in (spec.get("ref_types") or {}).items()}
        bp, inst = spec.get("book_page"), spec.get("instrument")
        if field not in CITE_FIELDS or not refs or not set(refs.values()) <= CITE_REF_TYPES:
            raise ValueError(f"{CONFIG}: {sid}: bad field or ref_types")
        if bp is None and inst is None:
            raise ValueError(f"{CONFIG}: {sid}: needs book_page or instrument")
        if bp is not None and re.compile(str(bp)).groups < 2:
            raise ValueError(f"{CONFIG}: {sid}: book_page needs two groups (book, page)")
        if inst is not None and re.compile(str(inst)).groups < 1:
            raise ValueError(f"{CONFIG}: {sid}: instrument needs a group")
        out[str(sid)] = Citation(field, None if bp is None else str(bp),
                                 None if inst is None else str(inst), refs)  # fmt: skip
    return out


def _lit(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def _values(pairs: dict[str, str]) -> str:
    return ", ".join(f"({_lit(k)}, {_lit(v)})" for k, v in sorted(pairs.items()))


def cite_sql(rules: dict[str, Citation], inst: str, out: str) -> str:
    """SQL creating `out` (from_uid, to_uid, ref_type, from_on) from the instrument view
    `inst`: each citing document of a listed source, joined to the record it cites."""
    parts = []
    for sid, c in sorted(rules.items()):
        types = _values(c.ref_types)
        base = (f"SELECT i.instrument_uid AS from_uid, i.recorded_on AS from_on, t.ref_type, "  # noqa: S608
                f"i.{c.field} AS txt FROM {inst} i JOIN (VALUES {types}) t(doc_type, ref_type) "
                f"ON t.doc_type = i.doc_type WHERE i.source_id = {_lit(sid)} "
                f"AND i.{c.field} IS NOT NULL")  # fmt: skip
        if c.book_page is not None:
            p = _lit(c.book_page)
            parts.append(f"""
                SELECT c.from_uid, x.instrument_uid AS to_uid, c.ref_type, c.from_on,
                       x.recorded_on AS to_on
                FROM (SELECT from_uid, from_on, ref_type,
                             unnest(regexp_extract_all(txt, {p}, 1)) AS book,
                             unnest(regexp_extract_all(txt, {p}, 2)) AS page
                      FROM ({base})) c
                JOIN {inst} x ON x.source_id = {_lit(sid)}
                 AND ltrim(x.book, '0') = ltrim(c.book, '0')
                 AND ltrim(x.page, '0') = ltrim(c.page, '0')""")  # noqa: S608
        if c.instrument is not None:
            p = _lit(c.instrument)
            parts.append(f"""
                SELECT c.from_uid, x.instrument_uid AS to_uid, c.ref_type, c.from_on,
                       x.recorded_on AS to_on
                FROM (SELECT from_uid, from_on, ref_type,
                             unnest(regexp_extract_all(txt, {p}, 1)) AS num
                      FROM ({base})) c
                JOIN {inst} x ON x.source_id = {_lit(sid)}
                 AND ltrim(x.instrument_number, '0') = ltrim(c.num, '0')""")  # noqa: S608
    if not parts:
        return (f"CREATE OR REPLACE TEMP TABLE {out} (from_uid VARCHAR, to_uid VARCHAR, "
                "ref_type VARCHAR, from_on DATE)")  # fmt: skip
    union = " UNION ALL ".join(parts)
    return (f"CREATE OR REPLACE TEMP TABLE {out} AS SELECT DISTINCT from_uid, to_uid, ref_type, "  # noqa: S608
            f"from_on FROM ({union}) WHERE from_uid <> to_uid AND from_on IS NOT NULL "
            "AND to_on IS NOT NULL AND to_on <= from_on")  # fmt: skip


def build(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    sources: list[str],
    out: str = "claim_event",
    config_dir: Path | None = None,
) -> None:
    """Create temp table `out` (uid, kind, basis, event_on, origin, from_uid) from the sources'
    stored rows (module docstring). Temp views and tables it makes are prefixed `out`_."""
    from equity.matching.resolve import _view

    srcs = sorted(set(sources))
    p = out + "_"
    _view(con, p + "event", lake, srcs, "judgment_event", EVENT_COLS)
    paper_events(con, p + "paper", lake, srcs)
    _view(con, p + "filing", lake, srcs, "judgment_lien_filing", FILING_COLS)
    _view(con, p + "clock", lake, srcs, "clock_event", CLOCK_COLS)
    _view(con, p + "ref", lake, srcs, "instrument_ref", REF_COLS)
    _view(con, p + "inst", lake, srcs, "instrument", INST_COLS)
    rules = {s: c for s, c in citations(config_dir).items() if s in srcs}
    con.execute(cite_sql(rules, p + "inst", p + "cite"))
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {out} AS
        SELECT DISTINCT * FROM (
            SELECT e.judgment_uid AS uid, k.kind, 'docket' AS basis, e.event_date AS event_on,
                   'judgment_event' AS origin, NULL::VARCHAR AS from_uid
            FROM {p}event e JOIN (VALUES {_values(JUDGMENT_EVENTS)}) k(v, kind)
              ON k.v = e.event
            UNION ALL
            SELECT e.judgment_uid, k.kind, 'docket', e.event_date, 'docket_entry', NULL
            FROM {p}paper e JOIN (VALUES {_values(JUDGMENT_EVENTS)}) k(v, kind)
              ON k.v = e.event
            UNION ALL
            SELECT f.judgment_uid, k.kind,
                   CASE WHEN f.venue = 'court' THEN 'docket' ELSE 'recorded' END,
                   f.filed_on, 'judgment_lien_filing', f.instrument_uid
            FROM {p}filing f JOIN (VALUES {_values(FILING_KINDS)}) k(v, kind)
              ON k.v = f.filing_kind
            UNION ALL
            SELECT c.judgment_uid, k.kind, 'docket', c.event_date, 'clock_event', NULL
            FROM {p}clock c JOIN (VALUES {_values(CLOCK_EVENTS)}) k(v, kind) ON k.v = c.event
            UNION ALL
            SELECT r.to_uid, k.kind, 'recorded', i.recorded_on, 'instrument_ref', r.from_uid
            FROM {p}ref r JOIN (VALUES {_values(REF_TYPES)}) k(v, kind) ON k.v = r.ref_type
            LEFT JOIN (SELECT instrument_uid, min(recorded_on) AS recorded_on FROM {p}inst
                       GROUP BY 1) i ON i.instrument_uid = r.from_uid
            UNION ALL
            SELECT c.to_uid, k.kind, 'recorded', c.from_on, 'citation', c.from_uid
            FROM {p}cite c JOIN (VALUES {_values(REF_TYPES)}) k(v, kind) ON k.v = c.ref_type
            UNION ALL
            SELECT DISTINCT instrument_uid, 'released', 'recorded', NULL::DATE, 'doc_type_raw',
                   NULL
            FROM {p}inst WHERE coalesce(doc_type_raw, '') LIKE '%(satisfied)'
        ) WHERE uid IS NOT NULL
    """)  # noqa: S608


def summary(con: duckdb.DuckDBPyConnection, out: str = "claim_event") -> dict[str, Any]:
    """Counts only: distinct claims per kind and origin."""
    rows = con.execute(
        f"SELECT kind, origin, count(DISTINCT uid) FROM {out} GROUP BY ALL ORDER BY ALL"  # noqa: S608
    ).fetchall()
    return {f"{k}.{o}": n for k, o, n in rows}
