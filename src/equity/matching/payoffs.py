"""Label open debts whose payoff was never checked (config/payoffs.yaml). Exact rules, no AI.

A debt with no release found reads as open. In Florida that is often not known: the clerks'
indexes print satisfactions that do not say which document they satisfy, so none can be tied to
its debt by citation. `label` writes the words "payoffs not checked" in claims.payoffs for an
unreleased debt of a configured state (by its source's prefix, 'fl.') unless

  - its source is one of the state's owed_lists: the publisher drops or marks what is paid; or
  - its source states a release of some claim on or before this debt's date (the coverage rule
    equity.matching.lien_status uses for judgments): payoffs were loaded, this one has none.

A debt with no date is labelled unless its source is an owed list.

Court sources measured in config/payment_records.yaml (written by `equity.quality.endings
since` from each source's stored endings): an unreleased claim of a listed source reads
"payoffs not checked" unless the source records payments from a year (since_year) in or before
the claim's entry year, and its date is known and not after today. since_year null: every
unreleased claim of the source reads so. A source not listed there is not changed by this rule.

Any unreleased claim of the run with a recorded partial payment (equity.matching.claim_events:
partial_payments > 0) reads "partly paid, balance not checked" (equity.debt_status.PARTLY_PAID)
instead: what is left is not computed, and it is never plain unpaid.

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

These words replace "payoffs not checked" (they are set last): the record says more than that
nobody looked. They do not replace "partly paid, balance not checked": a recorded payment is
the more specific fact. Neither is "unpaid", and neither is "no release found".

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
RECORDS = "payment_records.yaml"
NOT_CHECKED = "payoffs not checked"
PARTLY_PAID = debt_status.PARTLY_PAID
PARTIAL_TABLES = ("judgment_event", "judgment_lien_filing", "docket_entry")
DISPOSITION_NOT_READ = debt_status.DISPOSITION_NOT_READ
CASE_CLOSED = debt_status.CASE_CLOSED
CO_DEBTOR_SATISFIED = debt_status.CO_DEBTOR_SATISFIED
SAME_DEBTOR_SATISFIED = debt_status.SAME_DEBTOR_SATISFIED
TWIN_DEBTOR_UNKNOWN = debt_status.TWIN_DEBTOR_UNKNOWN


def states(config_dir: Path | None = None) -> dict[str, dict[str, str]]:
    """{state: {owed list source: why}}."""
    raw: dict[str, Any] = _load(CONFIG, config_dir)["states"]
    return {s: dict((c or {}).get("owed_lists") or {}) for s, c in raw.items()}


def records_since(config_dir: Path | None = None) -> dict[str, int | None]:
    """{court source: the entry year from which it records payments, None for never}. No file
    in config_dir: no source is measured."""
    from equity.config import CONFIG_DIR

    if not ((config_dir or CONFIG_DIR) / RECORDS).exists():
        return {}
    raw: dict[str, Any] = _load(RECORDS, config_dir).get("sources") or {}
    out: dict[str, int | None] = {}
    for sid, d in raw.items():
        y = (d or {}).get("since_year")
        out[str(sid)] = None if y is None else int(y)
    return out


def label(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str],
          config_dir: Path | None = None) -> None:  # fmt: skip
    """Fill claims.payoffs (a column of the run's claims table): the configured states, the
    measured court sources, partial payments, then the court endings not read (module
    docstring; last, so they win)."""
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
    measured = records_since(config_dir)
    con.execute("CREATE OR REPLACE TEMP TABLE po_since (source_id VARCHAR, since_year INTEGER)")
    if measured:
        con.executemany("INSERT INTO po_since VALUES (?, ?)", sorted(measured.items()))
    con.execute(
        """
        UPDATE claims SET payoffs = $words
        WHERE NOT released AND payoffs IS NULL
          AND source_id IN (SELECT source_id FROM po_since)
          AND NOT EXISTS (SELECT 1 FROM po_since s WHERE s.source_id = claims.source_id
                          AND s.since_year <= year(claims.claim_on)
                          AND claims.claim_on <= current_date)
        """,
        {"words": NOT_CHECKED},
    )
    con.execute("DROP TABLE po_since")
    # A judgment that later ended (vacated, satisfied, released) is not "partly paid" even if
    # `released` was not set for it (resolve sets it on 'satisfied' only).
    # A partial payment is stated only by a docket (judgment_event, docket_entry) or a lien
    # filing (claim_events.EVENT_REASONS, FILING_REASONS): read only the sources that have one.
    paid = [s for s in sorted(set(sources)) if _has_any(lake / s, PARTIAL_TABLES)]
    if paid:
        claim_events.build(con, lake, paid, "po_pp")
        claim_events.endings(con, "po_pp")
        con.execute(
            """
            UPDATE claims SET payoffs = $words
            WHERE NOT released
              AND claim_uid IN (SELECT uid FROM po_pp_ending
                                WHERE partial_payments > 0 AND NOT ended)
            """,
            {"words": PARTLY_PAID},
        )
        con.execute("DROP TABLE po_pp; DROP TABLE po_pp_ending")

    unread(con, lake, sources)


def _has_any(folder: Path, tables: tuple[str, ...]) -> bool:
    return any(any((folder / t).glob("*.parquet")) for t in tables)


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
          AND claims.payoffs IS DISTINCT FROM $partly
          AND (e.unread_dispositions > 0 OR coalesce(e.case_closed, false)
               OR coalesce(e.co_debtor_satisfied, false)
               OR coalesce(e.same_debtor_satisfied, false)
               OR coalesce(e.twin_debtor_unknown, false))
        """,
        {"unread": DISPOSITION_NOT_READ, "closed": CASE_CLOSED, "co": CO_DEBTOR_SATISFIED,
         "same": SAME_DEBTOR_SATISFIED, "unk": TWIN_DEBTOR_UNKNOWN, "mine": mine,
         "partly": debt_status.PARTLY_PAID},
    )  # fmt: skip
    con.execute("DROP TABLE po_cd; DROP TABLE po_cd_ending")


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Labelled debts by source."""
    return dict(
        con.execute(
            "SELECT source_id, count(*) FROM claims WHERE payoffs IS NOT NULL GROUP BY 1 ORDER BY 1"
        ).fetchall()
    )
