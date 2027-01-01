# Pilot golden harness — what it covers, and the gaps

These tests turn leads checked by hand (Westchester NY, Butler PA, Dauphin PA, Lancaster PA and
later batches) into cases that run on every code change. The aim, per the owner's instruction, is
to drive each case through the **platform's own code**, not a classifier written for the tests —
so that a change anywhere in that code can break a case. Real cases stay git-ignored under
`data/derived/pilots/golden/`; every value committed here is synthetic (no real names, addresses,
case numbers or dollar figures).

## Covered now — real code, runs in CI

| Check | Real function exercised | Fixtures |
|---|---|---|
| Is the judgment paid / still unpaid? | `equity.intake_docket.paid`, `unpaid_satisfactions` | `golden_dockets.json` → `test_real_paid_unpaid.py` |
| Does the debtor still own the parcel (as of a date)? | `equity.schema.temporal.owners_as_of` | `golden_ownership.json` → `test_real_ownership.py` |
| Gross equity by value source (value less open mortgages) | `equity.forensic.equity_by_value` | `golden_equity.json` → `test_real_equity.py` |

The paid/unpaid functions are pure (they take a docket `facts` mapping), so the golden dockets run
them directly. Ownership runs against a tiny **in-memory DuckDB** holding only the
`ownership_period` / `party` rows a case needs — the real `owners_as_of` query, no network, no
index (`--disable-socket` allows in-memory DuckDB). Same pattern will close equity and lien-life.

## Gaps — tracked as xfail, not silently passing (`test_gaps.py`)

| Check | Real function | Why it is a gap |
|---|---|---|
| Identity grade (A/B/C/reject) | `equity.search.grade_pair` (via `match_review._grade`) | Needs the 34 GB DuckDB search index; not available in CI. |
| Open encumbrances as of a date | `equity.schema.temporal.open_encumbrances_as_of` | In-memory-DuckDB reachable like ownership; planned next pass. |
| Lien life / staleness | `equity.rules.searches.sol_rules` | Reads `config/sol.yaml`; returns rules to apply — planned next pass. |
| Lien life / staleness | `equity.rules.searches.sol_rules` | Reads `config/sol.yaml`; returns rules to apply, not a verdict — planned next pass. |
| Overall lead verdict | (none) | There is no single end-to-end verdict function; that synthesis is the operator's. The harness checks each component, not one combined call. |

## Closing the gaps

- **Ownership/equity/lien-life** can become real CI tests by building a tiny **in-memory DuckDB**
  with only the rows each case needs and calling the real `temporal` / `forensic` / `sol_rules`
  functions — `--disable-socket` allows in-memory DuckDB, so no network. That is the next pass.
- **Grade** needs the index and will likely stay an xfail gap in CI, or move to an integration
  job that has the index. The xfail keeps the symbol pinned so a rename still fails loudly.
