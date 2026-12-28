# equity: working notes for Claude

A deterministic land and court records graph. It answers one question with evidence: *does
this debtor own reachable real property with equity behind our lien?*

## The one rule that shapes everything

**No AI in the system.** The runtime has no LLM calls, embeddings or ML models
(`ci/check_no_ai.py` and `ci/blocklist.toml` fail the build otherwise; that includes ML
matchers like Splink, dedupe and recordlinkage). Claude is the *operator*: it runs the
deterministic tools, reads their evidence, and writes up what the evidence shows. It never
adds a model, a score it invented, or a guess to the data. When a fact is not in the data,
say so.

## How to answer questions

1. **Search, don't scan.** Use the search index (`docs/search.md`), not raw lake Parquet:
   - CLI (fast, explained hits): `uv run python -m equity.search "NAME" --state OH`,
     `--show <ref>`, `--parcel <id>`, `--network <ref>`, `--address "..." --zip 12345`
   - Tools through the `equity-tools` MCP server: `search`, `show`, `parcel`, `grade`,
     `network`, `leads`, `facts`, `address`, `category` (same JSON as the CLI, read-only).
   - SQL through the `equity-search` MCP server (read-only DuckDB). Small, keyed queries
     only: filter on `name_key = name_key('...')`, `party_id`, `parcel_uid`, `state`. The
     stored table `debtor_owner_candidates` is fast; the `v_*` views recompute and can time
     out over MCP.
2. **Grade identity like the matcher does** (`src/equity/matching/resolve.py` rules):
   - **A (auto):** the debt is recorded against the parcel (`instrument_parcels`), or the
     same name with the same address (debtor address = owner mailing or property address).
   - **B (review):** same name and ZIP; same business name in the same county; same address
     with one extra middle initial.
   - **C (lead only):** same name in the same state, nothing else.
   - **Reject:** placeholder names (`39005 | <parcel id>`), surname only, conflicting
     suffixes (JR vs SR), the creditor itself (cities, treasurers, the state).
   Same name or same address in `--network` is a lead, never proof. Get the grade from the
   code, not by eye: `uv run python -m equity.search --grade <debtor_ref> <owner_ref>`.
3. **Equity is gross until netted:** parcel value as the source gives it (say whether
   appraised or assessed, and the tax year; never adjusted by an index or a ratio), minus
   recorded mortgages still open. A homestead is flagged, never subtracted: what it protects
   is the buyer's call (answers Q17, Q29). Flag transfers after the debt date
   (`src/equity/matching/transfers.py` lists the badges). Leads are never dropped for being
   expired, bankrupt, assigned or on a homestead: they are shown with the flag.
4. **Cite every fact** by ref (`source_id:party_id`, `parcel_uid`, `instrument_uid`) so it
   can be re-derived.

## Scoring

Scores are Claude applying the owner's rubric (`config/scoring_rubric.yaml`) by hand to a
deterministic fact sheet, never code and never a number Claude made up. While the rubric's
`status` is `draft`, label every score DRAFT. Scores rank recovery of debts the business holds
or may buy; never produce them for credit, insurance, employment or housing decisions, or as
a consumer report for anyone else (FCRA).

## Privacy

The repository is public. Never commit a real person's name, address or a dossier. Write
research output under `data/derived/` (git-ignored). Test fixtures are pseudonymized
(`TESTOWNER ...`); keep them that way.

## Workflows (in `.claude/`)

| Ask | Use |
|---|---|
| "Look up / dossier on <name or ref>" | skill `debtor-dossier` |
| "Find leads in <state> with <criteria>" | skill `lead-scan` (shortlist), then the saved workflow `verify-leads` for many leads at once |
| "What's on parcel <id>?" | skill `parcel-dossier` |
| "Who else is tied to <debt, name, parcel, case>?" | `uv run python -m equity.connections <ref>` (`--page` for one page); tool `connections`; every tool answer carries the short block (`docs/connections.md`) |
| "Title report on <parcel>" (optionally as of a date) | `uv run python -m equity.title_report <parcel> [--as-of YYYY-MM-DD]` (writes `data/derived/title_reports/`) |
| "Claim package / file note on <judgment>" | `uv run python -m equity.claim_package <judgment_ref> [--as-of YYYY-MM-DD]`: the eight questions, cited, each fact with the date its source was last read, plus one printable page (`.html`) for counsel (writes `data/derived/claim_packages/`) |
| "How fresh is <source>?" | `uv run python -m equity.freshness show <source_id>`; `... refresh` saves the lake's fetch dates to `data/derived/freshness.json` for machines with only the index |
| "Write SQL for ..." | skill `ontology-sql` |
| "Build / refresh / share the index" | skill `search-index-ops` |
| "Score / rank <lead> for recovery" | `uv run python -m equity.facts <lead_id>` (fact sheet), then skill `score-rubric` |
| "Score the top N leads in <state>" | saved workflow `score-people` (blind second scorer, private ledger) |
| "Watch <name / record / parcel>" / "what's new?" | add it to `config/private/watchlist.yaml`; `uv run python -m equity.watch` (also runs after every build) |
| "Trace assets / hidden property / fraudulent transfer / forensic dossier on <debtor>" | skill `forensic-trace`; saved workflow `asset-trace` for a full dossier |
| "Find <category> opportunities (surplus funds, tax deeds, unclaimed property, zombie seconds...)" | `uv run python -m equity.search --category <id> --state XX` (`--categories` lists the 18; coverage in `docs/categories.md`) |
| "Whose judgments should we buy in <state>?" | `uv run python -m equity.forensic --portfolios <STATE>` |
| "Export the leads / log a contact" | `uv run python -m equity.lead_export export --run <STATE>` (CSV under `data/derived/<run>/exports/`); `... log add --claim <uid> --channel phone --note "..."` (private, append-only) |
| "Log what we paid / spent / collected on a claim" | `uv run python -m equity.deal_ledger add --claim <uid> --kind paid --amount 4500`; `... summary [--run <STATE>]` (private, append-only; one ledger with `equity.ledger`: `data/derived/ledger/ledger.jsonl`; an old `data/derived/deal_ledger.jsonl` is copied in once by `uv run python -m equity.ledger merge-deal-ledger`, which checks the totals match; a mistake is a `--kind void --of <id>` entry). Recovered by grade and creditor type: `uv run python -m equity.ledger recovered`. Who does what: `... add --claim <uid> --kind task --responsible "..." --act "..." [--due DATE]`, then `--kind done --of <task id> --proof "..."`; `... tasks [--open]` |
| "Fill the buyer's intake sheet" | `uv run python -m equity.lead_export intake --run <STATE> [--min-amount 30000] [--no-header]`: the template's 119 columns (`config/intake_template.yaml`), blank where not collected; mega-bank creditors (FDIC, $10B+) are screened from `config/big_creditors.json` (`uv run python -m equity.big_creditors refresh` to rebuild it) |
| "Pull the dockets for <judgments>" (federal, from the IDB) | `uv run python -m equity.docket_pull pull --ref <record id>` or `--intake <csv>`: CourtListener entries (judgment, satisfaction, assignment, writs), paced at 5/min, 50/h, 125/day; cached under `data/derived/courtlistener/` |
| Verify one lead independently | subagent `lead-verifier` |
| "Golden cases" / "verify cases with the verifier" | skill `golden-session` (docs/golden-cases.md) |
| "Did a search change break anything?" | `uv run pytest tests/e2e` (every rule, synthetic) and `uv run python -m equity.search_golden` (owner's private cases) |

## Sessions

Three sessions share this repo: **data** (sources, lake builds), **cross-linking** (the
matcher, entity links) and **search** (this tooling). Use separate branches; the lake bucket
is shared. Get the index with `uv run python -m equity.search_index pull` instead of
rebuilding it, and only when the task needs it (search, leads, dossiers, scoring): each pull
downloads about 34 GB of billed bucket egress. Source, adapter, schema and test work does not
need it. A second pull of the same export downloads nothing; on a machine that keeps its disk,
add `--cache data/search_index_parts` so later exports download only the parts that changed.

## Checks

`make check` is exactly what CI runs (lint, mypy --strict, no-AI guard, secrets, tests,
coverage floors; about 25 minutes). Protected paths (`ci/`, `.github/`, `tests/golden/`,
`Makefile`, `pyproject.toml`, `config/sol.yaml`, `config/rules.yaml`, `config/doc_types.yaml`)
need the owner's review: never weaken them to pass CI.
