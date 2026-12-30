"""Label open debts whose payoff was never checked (config/payoffs.yaml). Exact rules, no AI.

A debt with no release found reads as open. In Florida that is often not known: the clerks'
indexes print satisfactions that do not say which document they satisfy, so none can be tied to
its debt by citation. `label` writes the words "payoffs not checked" in claims.payoffs for an
unreleased debt of a configured state (by its source's prefix, 'fl.') unless

  - its source is one of the state's owed_lists: the publisher drops or marks what is paid; or
  - its source states a release of some claim on or before this debt's date (the coverage rule
    equity.matching.lien_status uses for judgments): payoffs were loaded, this one has none.

payoffs is NULL otherwise. Nothing is dropped and no amount changes. A debt with no date is
labelled unless its source is an owed list.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load

CONFIG = "payoffs.yaml"
NOT_CHECKED = "payoffs not checked"


def states(config_dir: Path | None = None) -> dict[str, dict[str, str]]:
    """{state: {owed list source: why}}."""
    raw: dict[str, Any] = _load(CONFIG, config_dir)["states"]
    return {s: dict((c or {}).get("owed_lists") or {}) for s, c in raw.items()}


def label(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str],
          config_dir: Path | None = None) -> None:  # fmt: skip
    """Fill claims.payoffs (a column of the run's claims table) for the configured states."""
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


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Labelled debts by source."""
    return dict(
        con.execute(
            "SELECT source_id, count(*) FROM claims WHERE payoffs IS NOT NULL GROUP BY 1 ORDER BY 1"
        ).fetchall()
    )
