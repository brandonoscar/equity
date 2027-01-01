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
    doc_type_raw          a lien list's row marked with a status (equity.debt_status: '(satisfied)'
                          for paid, '(vacated)', '(released)', '(dismissed)', '(written off)')
                          -> released, no date, when the status closes a debt; dismissed and
                          written off are kept only as statements unless the owner's setting
                          closes them
    data_issue            in a CountySuite court (closed_case_sources), a disposition the court
                          printed on the judgment that the source's
                          config does not map (DISPOSITION_ISSUE: 'Settled', 'Discontinued',
                          'Released', 'Vacated', or 'Satisfied' with no date): a statement only
                          (reason disposition_not_read, the printed word in `said`), never a
                          release. The judgment's own record says something happened to it,
                          so it cannot read as plainly unpaid (equity.debt_status)
    court_case            a judgment whose case the court marks closed, in a source whose
                          platform prints the case's own open or closed flag
                          (closed_case_sources: CountySuite prothonotaries): a statement only
                          (reason case_closed, the word in `said`), never a release. The court
                          closed the case and the judgment carries no disposition: how it ended
                          is not stated, so it cannot read as plainly unpaid either
    judgment_event        in a CountySuite court, one line of a judgment entered against several
                          debtors (the court gives each debtor its own judgment id: same case,
                          same entry date, same amount, same creditors) whose co-debtor's line
                          the court marks
                          satisfied: a statement only on the silent line (reason
                          co_debtor_satisfied, from_uid the satisfied line), never a release.
                          A vacated co-debtor line says nothing of this one (a judgment is
                          often vacated as to one defendant); lines with no amount are not tied.
                          Lines are co-debtors only when their debtors (judgment_obligor:
                          party id or name words) are disjoint; when they share a debtor the
                          reason is same_debtor_satisfied (the same debtor listed twice). A
                          garnishee's line (role 'garnishee', a name ending '- Garnishee' or
                          '- Garn', or a bank's name: BANK_WORDS) neither gets nor gives any
                          of them; when either line has no debtor
                          stored the reason is twin_satisfied_debtor_unknown (twins)

Nothing here says a claim is still owed: a claim with no statement may simply have one that
is not loaded.

How a judgment ended, exactly: build also keeps `out`_statement, one row per statement with
what the record says (reason), not only its kind:

    reason   satisfied             paid in full (judgment_event satisfied, a satisfaction
                                   filing, a paper, or a lien list's '(satisfied)' mark)
             vacated               set aside by the court (judgment_event or filing vacated)
             released              a recorded release (filing release, instrument_ref,
                                   citation)
             partial_satisfaction  paid in part, with its amount where the record prints one:
                                   the judgment stands (kind NULL: not in `out`)
             dismissed, written_off  a lien list's printed status (equity.debt_status): not
                                   paid; ends the claim only under the owner's setting
             disposition_not_read  the court printed a disposition the config does not map
                                   (kind NULL: not in `out`); the word is in `said`
             case_closed           the judgment's case is marked closed (kind NULL)
             co_debtor_satisfied   a co-debtor's line of the same judgment reads satisfied
                                   (kind NULL); from_uid is that line
             same_debtor_satisfied  the same debtor's other line of the same judgment reads
                                   satisfied (kind NULL); from_uid is that line
             twin_satisfied_debtor_unknown  a line of the same judgment reads satisfied and
                                   one of the two has no debtor stored (kind NULL)
             assigned, renewed, revived
    amount   the amount the statement prints (a partial satisfaction's), else NULL
    said     the word the record printed, for a disposition_not_read, else NULL
    source_id, cite   the source and the stored row ('table:row_id') it was read from

and endings(con, out) folds them to one row per claim (`out`_ending): whether it ended, by
what and on what date, what was paid in part, the dispositions printed and not read, the last
assignment and renewal, and every statement in date order.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import debt_status
from equity.config import CONFIG_DIR, _load

CONFIG = "claim_citations.yaml"
V = "VARCHAR"
EVENT_COLS = {"row_id": V, "source_id": V, "judgment_uid": V, "event": V, "event_date": "DATE",
              "amount": "DECIMAL(14,2)", "superseded_at": "TIMESTAMP"}  # fmt: skip
FILING_COLS = {"row_id": V, "source_id": V, "judgment_uid": V, "venue": V, "filing_kind": V,
               "filed_on": "DATE", "instrument_uid": V}  # fmt: skip
CLOCK_COLS = {"row_id": V, "source_id": V, "judgment_uid": V, "event": V, "event_date": "DATE"}
REF_COLS = {"row_id": V, "source_id": V, "from_uid": V, "to_uid": V, "ref_type": V}
ISSUE_COLS = {"row_id": V, "source_id": V, "issue_code": V, "detail": V,
              "superseded_at": "TIMESTAMP"}  # fmt: skip
# The data_issue an adapter writes for a judgment disposition its config does not map
# (equity.adapters.countysuite): detail carries judgment_uid and the printed disposition.
DISPOSITION_ISSUE = "judgment_disposition_unmapped"
CASE_COLS = {"row_id": V, "case_uid": V, "source_id": V, "status": V,
             "superseded_at": "TIMESTAMP"}  # fmt: skip
JUDG_COLS = {"judgment_uid": V, "case_uid": V, "source_id": V, "entered_on": "DATE",
             "principal": "DECIMAL(14,2)", "superseded_at": "TIMESTAMP"}  # fmt: skip
# Platforms whose court_case.status is the court's own open/closed flag for the case
# (equity.adapters.countysuite writes 'closed' when the portal says the case is not open).
# The same adapters are the only ones that write DISPOSITION_ISSUE.
CLOSED_CASE_PLATFORMS = frozenset({"countysuite", "countysuite_portal", "countysuite_listing"})
CLOSED_WORD = "closed"
HOLDER_COLS = {"claim_uid": V, "holder_party_id": V, "source_id": V,
               "superseded_at": "TIMESTAMP"}  # fmt: skip
OBLIGOR_COLS = {"judgment_uid": V, "party_id": V, "role": V, "source_id": V,
                "superseded_at": "TIMESTAMP"}  # fmt: skip
PARTY_COLS = {"party_id": V, "raw_name": V, "source_id": V, "superseded_at": "TIMESTAMP"}
CASE_PARTY_COLS = {"case_uid": V, "party_id": V, "role": V, "source_id": V,
                   "superseded_at": "TIMESTAMP"}  # fmt: skip
# A garnishee (a bank or employer served with a writ) is listed by CountySuite as a line of the
# judgment, with the debtor's case, date, amount and creditor; it owes nothing on it. Known by
# the role 'garnishee' (judgment_obligor or case_party) where an adapter writes one, else by
# its name: CountySuite prints 'BANK - Garnishee', shortened ('- Garn') or cut at 50
# characters ('- Garnish', '- Garnishe'). Only after a dash or paren, at the end: surnames such
# as Garner or Garnett are not garnishees.
GARNISHEE_ROLE = "garnishee"
GARNISHEE_NAME = r"(?i)\bgarnishee\b|[-(]\s*garn(ish(e|ee)?)?\)?\s*$"
# CountySuite also lists a writ's garnishee bank with no garnishee mark at all ('TESTCITY BANK
# N.A.'), with the debtor's case, date, amount and creditor. A line whose party has one of these
# words (whole words, after punctuation becomes a space) is read as a garnishee's: it neither
# gets nor gives a twin statement, so it reads as it did before the twin rule, and so does a
# person whose only satisfied twin is such a line. A bank that really is a co-debtor loses the
# label too: that costs a "not stated" reading, never a "paid" one. 'TRUST' alone is not here:
# a family trust is a debtor; 'TRUST COMPANY' is.
BANK_WORDS = ("BANK", "BANKS", "BANCORP", "BANCSHARES", "BANKING", "CREDIT UNION", "CU",
              "FCU", "N A", "NATIONAL ASSOCIATION", "SAVINGS", "FSB", "TRUST COMPANY",
              "TRUST CO", "PSECU", "FARGO")  # fmt: skip
BANK_NAME = "(^| )(" + "|".join(BANK_WORDS) + ")( |$)"
INST_COLS = {"row_id": V, "instrument_uid": V, "source_id": V, "doc_type": V, "doc_type_raw": V,
             "recorded_on": "DATE", "instrument_number": V, "book": V, "page": V,
             "legal_desc_raw": V}  # fmt: skip

# judgment_event / judgment_lien_filing / clock_event values -> kind.
JUDGMENT_EVENTS = {"satisfied": "released", "vacated": "released", "assigned": "assigned",
                   "renewed": "renewed", "revived": "renewed"}  # fmt: skip
FILING_KINDS = {"satisfaction": "released", "release": "released", "vacated": "released",
                "assignment": "assigned", "renewal": "renewed", "revival": "renewed"}  # fmt: skip
CLOCK_EVENTS = {"renewal_granted": "renewed", "revived": "renewed"}
REF_TYPES = {"releases": "released", "assigns": "assigned"}
# ... -> reason: what the statement says, exactly (module docstring). Every value of the
# schema's event and filing_kind lists has one; the ones with no kind above (partial
# satisfaction) are statements but not releases.
EVENT_REASONS = {"satisfied": "satisfied", "vacated": "vacated", "assigned": "assigned",
                 "renewed": "renewed", "revived": "revived",
                 "partial_satisfaction": "partial_satisfaction"}  # fmt: skip
FILING_REASONS = {"satisfaction": "satisfied", "release": "released", "vacated": "vacated",
                  "assignment": "assigned", "renewal": "renewed", "revival": "revived",
                  "partial_satisfaction": "partial_satisfaction"}  # fmt: skip
CLOCK_REASONS = {"renewal_granted": "renewed", "revived": "revived"}
REF_REASONS = {"releases": "released", "assigns": "assigned"}
# reasons that end a claim, the first winning when two fall on one date
ENDING_REASONS = ("satisfied", "vacated", "released")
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


@cache
def closed_case_sources(config_dir: Path | None = None) -> frozenset[str]:
    """Sources whose court_case.status is the court's own closed flag: the court configs
    (config/courts_state) of a CLOSED_CASE_PLATFORMS platform."""
    out = set()
    for path in sorted(((config_dir or CONFIG_DIR) / "courts_state").glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        if (isinstance(spec, dict) and spec.get("platform") in CLOSED_CASE_PLATFORMS
                and spec.get("source_id")):  # fmt: skip
            out.add(str(spec["source_id"]))
    return frozenset(out)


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


def _pairs(kinds: dict[str, str], reasons: dict[str, str]) -> str:
    """VALUES rows (value, kind or NULL, reason) for every value with a reason."""
    if set(kinds) - set(reasons):
        raise ValueError(f"no reason for {sorted(set(kinds) - set(reasons))}")
    kind = {k: (_lit(kinds[k]) if k in kinds else "NULL::VARCHAR") for k in reasons}
    return ", ".join(f"({_lit(k)}, {kind[k]}, {_lit(r)})" for k, r in sorted(reasons.items()))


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
    debt_status.install(con)
    _view(con, p + "event", lake, srcs, "judgment_event", EVENT_COLS)
    paper_events(con, p + "paper", lake, srcs)
    _view(con, p + "filing", lake, srcs, "judgment_lien_filing", FILING_COLS)
    _view(con, p + "clock", lake, srcs, "clock_event", CLOCK_COLS)
    _view(con, p + "ref", lake, srcs, "instrument_ref", REF_COLS)
    _view(con, p + "inst", lake, srcs, "instrument", INST_COLS)
    closed = sorted(set(srcs) & closed_case_sources())
    _view(con, p + "issue", lake, closed, "data_issue", ISSUE_COLS)
    _view(con, p + "case", lake, closed, "court_case", CASE_COLS)
    _view(con, p + "judg", lake, closed, "judgment", JUDG_COLS)
    _view(con, p + "holder", lake, closed, "claim_holder", HOLDER_COLS)
    _view(con, p + "oblig", lake, closed, "judgment_obligor", OBLIGOR_COLS)
    _view(con, p + "party", lake, closed, "party", PARTY_COLS)
    _view(con, p + "cparty", lake, closed, "case_party", CASE_PARTY_COLS)
    twins(con, p)
    rules = {s: c for s, c in citations(config_dir).items() if s in srcs}
    con.execute(cite_sql(rules, p + "inst", p + "cite"))
    ev = _pairs(JUDGMENT_EVENTS, EVENT_REASONS)
    fk = _pairs(FILING_KINDS, FILING_REASONS)
    ck = _pairs(CLOCK_EVENTS, CLOCK_REASONS)
    rf = _pairs(REF_TYPES, REF_REASONS)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {p}statement AS
        SELECT DISTINCT * FROM (
            SELECT e.judgment_uid AS uid, k.kind, k.reason, 'docket' AS basis,
                   e.event_date AS event_on, 'judgment_event' AS origin, NULL::VARCHAR AS from_uid,
                   e.amount, e.source_id, 'judgment_event:' || e.row_id AS cite,
                   NULL::VARCHAR AS said
            FROM {p}event e JOIN (VALUES {ev}) k(v, kind, reason) ON k.v = e.event
            UNION ALL
            SELECT e.judgment_uid, k.kind, k.reason, 'docket', e.event_date, 'docket_entry',
                   NULL, NULL, NULL, NULL, NULL
            FROM {p}paper e JOIN (VALUES {ev}) k(v, kind, reason) ON k.v = e.event
            UNION ALL
            SELECT f.judgment_uid, k.kind, k.reason,
                   CASE WHEN f.venue = 'court' THEN 'docket' ELSE 'recorded' END,
                   f.filed_on, 'judgment_lien_filing', f.instrument_uid, NULL, f.source_id,
                   'judgment_lien_filing:' || f.row_id, NULL
            FROM {p}filing f JOIN (VALUES {fk}) k(v, kind, reason) ON k.v = f.filing_kind
            UNION ALL
            SELECT c.judgment_uid, k.kind, k.reason, 'docket', c.event_date, 'clock_event', NULL,
                   NULL, c.source_id, 'clock_event:' || c.row_id, NULL
            FROM {p}clock c JOIN (VALUES {ck}) k(v, kind, reason) ON k.v = c.event
            UNION ALL
            SELECT r.to_uid, k.kind, k.reason, 'recorded', i.recorded_on, 'instrument_ref',
                   r.from_uid, NULL, r.source_id, 'instrument_ref:' || r.row_id, NULL
            FROM {p}ref r JOIN (VALUES {rf}) k(v, kind, reason) ON k.v = r.ref_type
            LEFT JOIN (SELECT instrument_uid, min(recorded_on) AS recorded_on FROM {p}inst
                       GROUP BY 1) i ON i.instrument_uid = r.from_uid
            UNION ALL
            SELECT c.to_uid, k.kind, k.reason, 'recorded', c.from_on, 'citation', c.from_uid,
                   NULL, NULL, NULL, NULL
            FROM {p}cite c JOIN (VALUES {rf}) k(v, kind, reason) ON k.v = c.ref_type
            UNION ALL
            SELECT DISTINCT instrument_uid,  -- the record's status mark (equity.debt_status)
                   CASE WHEN status_closed(debt_status(doc_type_raw)) THEN 'released' END,
                   replace(debt_status(doc_type_raw), 'paid', 'satisfied'), 'recorded',
                   NULL::DATE, 'doc_type_raw', NULL, NULL, source_id, 'instrument:' || row_id,
                   NULL
            FROM {p}inst WHERE debt_status(doc_type_raw) <> 'open'
            UNION ALL
            SELECT json_extract_string(i.detail, 'judgment_uid'), NULL, 'disposition_not_read',
                   'docket', NULL::DATE, 'data_issue', NULL, NULL, i.source_id,
                   'data_issue:' || i.row_id,
                   nullif(trim(json_extract_string(i.detail, 'disposition')), '')
            FROM {p}issue i
            WHERE i.issue_code = {_lit(DISPOSITION_ISSUE)} AND i.superseded_at IS NULL
            UNION ALL
            SELECT j.judgment_uid, NULL, 'case_closed', 'docket', NULL::DATE, 'court_case',
                   NULL, NULL, c.source_id, 'court_case:' || c.row_id, c.status
            FROM {p}case c JOIN {p}judg j ON j.case_uid = c.case_uid AND j.source_id = c.source_id
            WHERE c.superseded_at IS NULL AND j.superseded_at IS NULL
              AND lower(trim(c.status)) = {_lit(CLOSED_WORD)}
            UNION ALL
            SELECT uid, NULL, reason, 'docket', event_on, 'judgment_event', from_uid, NULL,
                   source_id, cite, NULL
            FROM {p}twin
        ) WHERE uid IS NOT NULL
    """)  # noqa: S608
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {out} AS
        SELECT DISTINCT uid, kind, basis, event_on, origin, from_uid FROM {p}statement
        WHERE kind IS NOT NULL
    """)  # noqa: S608


def twins(con: duckdb.DuckDBPyConnection, p: str) -> None:
    """Temp table `p`twin (uid, from_uid, reason, event_on, source_id, cite): lines of one
    judgment (same case, entry date, amount and creditors; both amounts printed) where the
    other line, from_uid, reads satisfied (a judgment_event not superseded) and this one is
    against a known debtor. reason co_debtor_satisfied when the two lines name no debtor in
    common (party id or name words), same_debtor_satisfied when they share one (the same
    debtor listed twice: the record does not say whether it is a second listing or a second
    judgment), twin_satisfied_debtor_unknown when either line has no debtor stored (who the
    satisfaction was for is not known). None when either line names a garnishee or a bank
    (BANK_WORDS): a garnishee owes nothing on the judgment, and its line is read as before.
    Names are compared word for word: one debtor typed two ways ('NADINE' / 'DADINE') reads
    as two."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {p}debtor AS
        SELECT o.judgment_uid, o.source_id,
               list(DISTINCT coalesce(nullif(array_to_string(list_sort(list_distinct(
                   string_split(trim(regexp_replace(upper(coalesce(n.raw_name, '')),
                                                    '[^A-Z0-9]+', ' ', 'g')), ' '))), ' '),
                   ''), 'id:' || o.party_id)) AS ks,
               bool_or(lower(trim(coalesce(o.role, ''))) = {_lit(GARNISHEE_ROLE)}
                       OR coalesce(regexp_matches(n.raw_name, {_lit(GARNISHEE_NAME)}), false)
                       OR cp.party_id IS NOT NULL) AS garnishee,
               bool_or(regexp_matches(trim(regexp_replace(upper(coalesce(n.raw_name, '')),
                                                          '[^A-Z0-9]+', ' ', 'g')),
                                      {_lit(BANK_NAME)})) AS bank
        FROM {p}oblig o
        JOIN {p}judg j ON j.judgment_uid = o.judgment_uid AND j.source_id = o.source_id
         AND j.superseded_at IS NULL
        LEFT JOIN (SELECT DISTINCT party_id, source_id, raw_name FROM {p}party
                   WHERE superseded_at IS NULL) n
          ON n.party_id = o.party_id AND n.source_id = o.source_id
        LEFT JOIN (SELECT DISTINCT case_uid, party_id, source_id FROM {p}cparty
                   WHERE superseded_at IS NULL
                     AND lower(trim(role)) = {_lit(GARNISHEE_ROLE)}) cp
          ON cp.case_uid = j.case_uid AND cp.party_id = o.party_id
         AND cp.source_id = o.source_id
        WHERE o.superseded_at IS NULL AND o.party_id IS NOT NULL
        GROUP BY ALL
    """)  # noqa: S608
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {p}twin AS
        WITH h AS (
            SELECT claim_uid, source_id,
                   list(DISTINCT holder_party_id ORDER BY holder_party_id) AS hs
            FROM {p}holder WHERE superseded_at IS NULL AND holder_party_id IS NOT NULL
            GROUP BY ALL)
        SELECT DISTINCT j.judgment_uid AS uid, t.judgment_uid AS from_uid,
               CASE WHEN dj.ks IS NULL OR dt.ks IS NULL THEN 'twin_satisfied_debtor_unknown'
                    WHEN list_has_any(dj.ks, dt.ks) THEN 'same_debtor_satisfied'
                    ELSE 'co_debtor_satisfied' END AS reason,
               e.event_date AS event_on, e.source_id, 'judgment_event:' || e.row_id AS cite
        FROM {p}judg j
        JOIN {p}judg t ON t.case_uid = j.case_uid AND t.source_id = j.source_id
         AND t.judgment_uid <> j.judgment_uid AND t.entered_on = j.entered_on
         AND t.principal = j.principal AND t.superseded_at IS NULL
        JOIN h hj ON hj.claim_uid = j.judgment_uid AND hj.source_id = j.source_id
        JOIN h ht ON ht.claim_uid = t.judgment_uid AND ht.source_id = t.source_id
         AND ht.hs = hj.hs
        LEFT JOIN {p}debtor dj ON dj.judgment_uid = j.judgment_uid
         AND dj.source_id = j.source_id
        LEFT JOIN {p}debtor dt ON dt.judgment_uid = t.judgment_uid
         AND dt.source_id = t.source_id
        JOIN {p}event e ON e.judgment_uid = t.judgment_uid AND e.source_id = t.source_id
         AND e.event = 'satisfied' AND e.superseded_at IS NULL
        WHERE j.superseded_at IS NULL AND NOT coalesce(dj.garnishee OR dj.bank, false)
          AND NOT coalesce(dt.garnishee OR dt.bank, false)
    """)  # noqa: S608


def summary(con: duckdb.DuckDBPyConnection, out: str = "claim_event") -> dict[str, Any]:
    """Counts only: distinct claims per kind and origin."""
    rows = con.execute(
        f"SELECT kind, origin, count(DISTINCT uid) FROM {out} GROUP BY ALL ORDER BY ALL"  # noqa: S608
    ).fetchall()
    return {f"{k}.{o}": n for k, o, n in rows}


ENDING_SQL = """
CREATE OR REPLACE TEMP TABLE {out}_ending AS
SELECT uid,
       bool_or(reason IN ({ends})) AS ended,
       arg_min(reason, {{'on': coalesce(event_on, DATE '9999-12-31'), 'rank': {rank}}})
         FILTER (WHERE reason IN ({ends})) AS ended_by,
       min(event_on) FILTER (WHERE reason IN ({ends})) AS ended_on,
       count(*) FILTER (WHERE reason = 'partial_satisfaction') AS partial_payments,
       sum(amount) FILTER (WHERE reason = 'partial_satisfaction') AS partly_paid,
       max(event_on) FILTER (WHERE reason = 'partial_satisfaction') AS last_partial_on,
       count(*) FILTER (WHERE reason = 'disposition_not_read') AS unread_dispositions,
       bool_or(reason = 'case_closed') AS case_closed,
       bool_or(reason = 'co_debtor_satisfied') AS co_debtor_satisfied,
       bool_or(reason = 'same_debtor_satisfied') AS same_debtor_satisfied,
       bool_or(reason = 'twin_satisfied_debtor_unknown') AS twin_debtor_unknown,
       list(DISTINCT said ORDER BY said) FILTER (WHERE reason = 'disposition_not_read'
                                                 AND said IS NOT NULL) AS unread_words,
       max(event_on) FILTER (WHERE reason = 'assigned') AS last_assigned_on,
       max(event_on) FILTER (WHERE reason IN ('renewed', 'revived')) AS last_renewed_on,
       list(DISTINCT source_id ORDER BY source_id) FILTER (WHERE source_id IS NOT NULL)
         AS sources,
       list({{'reason': reason, 'on': event_on, 'amount': amount, 'basis': basis,
              'origin': origin, 'cite': cite, 'said': said}}
         ORDER BY event_on NULLS LAST, reason, cite)
         AS statements
FROM {out}_statement GROUP BY uid
"""


def ending_reasons() -> tuple[str, ...]:
    """ENDING_REASONS, then dismissed and written_off where the owner's setting in
    config/debt_status.yaml says they close a debt (both false: today's behaviour)."""
    closed = debt_status.closed_statuses()
    return ENDING_REASONS + tuple(r for r in ("dismissed", "written_off") if r in closed)


def endings(con: duckdb.DuckDBPyConnection, out: str = "claim_event") -> None:
    """Create temp table `out`_ending from `out`_statement (build makes it): one row per claim
    with a statement. ended: a satisfied, vacated or released statement; ended_by the earliest
    such (on one date, satisfied before vacated before released; an undated '(satisfied)' mark
    last); partial payments counted and summed where they print an amount (the judgment
    stands); dispositions the court printed and the config does not map counted, with their
    words (unread_dispositions, unread_words: not an ending), and whether the court marks its
    case closed (case_closed: not an ending either), and whether a co-debtor's line of the same
    judgment reads satisfied (co_debtor_satisfied: not an ending), or the same debtor's other
    line (same_debtor_satisfied), or a line whose debtor is not stored (twin_debtor_unknown):
    none an ending. A claim with no row has no
    statement loaded, which is not proof it is owed."""
    reasons = ending_reasons()
    ends = ", ".join(_lit(r) for r in reasons)
    rank = (
        "CASE reason "
        + " ".join(f"WHEN {_lit(r)} THEN {i}" for i, r in enumerate(reasons))
        + " END"
    )
    con.execute(ENDING_SQL.format(out=out, ends=ends, rank=rank))
