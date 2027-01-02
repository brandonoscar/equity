"""Label open debts whose payoff was never checked (config/payoffs.yaml). Exact rules, no AI.

A debt with no release found reads as open. In Florida that is often not known: the clerks'
indexes print satisfactions that do not say which document they satisfy, so none can be tied to
its debt by citation. `label` writes the words "payoffs not checked" in claims.payoffs for an
unreleased debt of a configured state (by its source's prefix, 'fl.') unless

  - its source is one of the state's owed_lists: the publisher drops or marks what is paid; or
  - its source states a release of some claim on or before this debt's date (the coverage rule
    equity.matching.lien_status uses for judgments): payoffs were loaded, this one has none.

In a court whose platform prints the case's own closed flag and writes the dispositions its
config leaves unmapped (equity.matching.claim_events.closed_case_sources: CountySuite), an
unreleased judgment that has not ended reads

  - "court disposition not read" (equity.debt_status.DISPOSITION_NOT_READ) when the court printed
    a disposition the config does not map (Settled, Discontinued, Released, an undated
    Satisfied): its own record says something happened to it; or else
  - "co-debtor's line satisfied, this one not stated" (equity.debt_status.CO_DEBTOR_SATISFIED)
    when the court marked the same judgment satisfied for a co-debtor and printed nothing on
    this debtor's line; or else
  - "same debtor's other line satisfied, this one not stated"
    (equity.debt_status.SAME_DEBTOR_SATISFIED) when the satisfied line names the same debtor
    (before the co-debtor reading); or else
  - "a line of this judgment satisfied, whose not stored" (equity.debt_status.TWIN_DEBTOR_UNKNOWN)
    when a satisfied line of the same judgment, or this one, has no debtor stored; or else
  - "case closed, payoff not stated" (equity.debt_status.CASE_CLOSED) when the court marks its
    case closed and printed no disposition.

These words replace "payoffs not checked": the record says more than that nobody looked. Neither
is "unpaid", and neither is "no release found".

payoffs is NULL otherwise. Nothing is dropped and no amount changes. A debt with no date is
labelled unless its source is an owed list.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from equity import debt_status
from equity.config import _load

CONFIG = "payoffs.yaml"
NOT_CHECKED = "payoffs not checked"
DISPOSITION_NOT_READ = debt_status.DISPOSITION_NOT_READ
CASE_CLOSED = debt_status.CASE_CLOSED
CO_DEBTOR_SATISFIED = debt_status.CO_DEBTOR_SATISFIED
SAME_DEBTOR_SATISFIED = debt_status.SAME_DEBTOR_SATISFIED
TWIN_DEBTOR_UNKNOWN = debt_status.TWIN_DEBTOR_UNKNOWN


def states(config_dir: Path | None = None) -> dict[str, dict[str, str]]:
    """{state: {owed list source: why}}."""
    raw: dict[str, Any] = _load(CONFIG, config_dir)["states"]
    return {s: dict((c or {}).get("owed_lists") or {}) for s, c in raw.items()}


def label(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str],
          config_dir: Path | None = None) -> None:  # fmt: skip
    """Fill claims.payoffs (a column of the run's claims table) for the configured states, then
    the court endings not read (module docstring; last, so they win)."""
    from equity.matching import claim_events

    for state, owed in sorted(states(config_dir).items()):
        prefix = state.lower() + "."
        mine = sorted({s for s in sources if s.startswith(prefix)} - set(owed))
        if not mine:
            continue
        claim_events.build(con, lake, mine, "po_ce")
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE po_first AS
            SELECT c.source_id, min(e.event_on) AS first_release
            FROM po_ce e JOIN claims c ON c.claim_uid = e.uid
            WHERE e.kind = 'released' AND e.event_on IS NOT NULL GROUP BY 1
            """
        )
        con.execute(
            """
            UPDATE claims SET payoffs = $words
            WHERE NOT released AND list_contains($mine, source_id)
              AND claim_uid NOT IN (SELECT uid FROM po_ce
                                    WHERE kind = 'released' AND uid IS NOT NULL)
              AND NOT EXISTS (SELECT 1 FROM po_first f WHERE f.source_id = claims.source_id
                              AND f.first_release <= claims.claim_on)
            """,
            {"words": NOT_CHECKED, "mine": mine},
        )
        con.execute("DROP TABLE po_ce; DROP TABLE po_first")
    unread(con, lake, sources)


def unread(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """claims.payoffs of the court endings not read (module docstring), for the sources of the
    run that claim_events reads them for."""
    from equity.matching import claim_events

    mine = sorted(set(sources) & claim_events.closed_case_sources())
    if not mine:
        return
    claim_events.build(con, lake, mine, "po_cd")
    claim_events.endings(con, "po_cd")
    con.execute(
        """
        UPDATE claims SET payoffs = CASE WHEN e.unread_dispositions > 0 THEN $unread
                                         WHEN coalesce(e.same_debtor_satisfied, false) THEN $same
                                         WHEN coalesce(e.co_debtor_satisfied, false) THEN $co
                                         WHEN coalesce(e.twin_debtor_unknown, false) THEN $unk
                                         ELSE $closed END
        FROM po_cd_ending e
        WHERE claims.claim_uid = e.uid AND list_contains($mine, claims.source_id)
          AND NOT claims.released AND NOT coalesce(e.ended, false)
          AND (e.unread_dispositions > 0 OR coalesce(e.case_closed, false)
               OR coalesce(e.co_debtor_satisfied, false)
               OR coalesce(e.same_debtor_satisfied, false)
               OR coalesce(e.twin_debtor_unknown, false))
        """,
        {"unread": DISPOSITION_NOT_READ, "closed": CASE_CLOSED, "co": CO_DEBTOR_SATISFIED,
         "same": SAME_DEBTOR_SATISFIED, "unk": TWIN_DEBTOR_UNKNOWN, "mine": mine},
    )  # fmt: skip
    con.execute("DROP TABLE po_cd; DROP TABLE po_cd_ending")


def court_ending(lake: Path, src: str, uids: list[str],
                 config_dir: Path | None = None) -> str | None:  # fmt: skip
    """The court-ending reading (module docstring) for these judgments of one source, or None
    when the record states no such ending. For a source on a closed-case platform only
    (equity.matching.claim_events.closed_case_sources: CountySuite); None for any other source
    and for a judgment the court marks ended (satisfied, vacated or released): the caller reads
    that ending from its own record. The claim package (equity.claim_package) reads this so the
    payoff it prints agrees with what claims.payoffs and the exports print: a judgment whose
    court printed a disposition the config does not map, or whose case the court closed with no
    disposition on it, is a payoff not stated, never a figure. The precedence is payoffs.unread's:
    an unread disposition, then a satisfied co-/same-/twin line, then a closed case."""
    from equity.matching import claim_events

    if not uids or src not in claim_events.closed_case_sources(config_dir):
        return None
    con = duckdb.connect()
    try:
        claim_events.build(con, lake, [src], "ce_rd", config_dir)
        claim_events.endings(con, "ce_rd")
        # uids are bound parameters below; only their count is inlined into the IN list.
        rows = con.execute(
            "SELECT coalesce(unread_dispositions, 0) > 0, coalesce(same_debtor_satisfied, false),"  # noqa: S608
            " coalesce(co_debtor_satisfied, false), coalesce(twin_debtor_unknown, false),"
            " coalesce(case_closed, false) FROM ce_rd_ending"
            f" WHERE uid IN ({', '.join('?' for _ in uids)}) AND NOT coalesce(ended, false)",
            uids,
        ).fetchall()
    finally:
        con.close()
    readings = ((0, DISPOSITION_NOT_READ), (1, SAME_DEBTOR_SATISFIED), (2, CO_DEBTOR_SATISFIED),
                (3, TWIN_DEBTOR_UNKNOWN), (4, CASE_CLOSED))  # fmt: skip
    for i, word in readings:
        if any(r[i] for r in rows):
            return word
    return None


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Labelled debts by source."""
    return dict(
        con.execute(
            "SELECT source_id, count(*) FROM claims WHERE payoffs IS NOT NULL GROUP BY 1 ORDER BY 1"
        ).fetchall()
    )
