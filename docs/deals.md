# Deal pipeline (`equity.deals`)

A deal is one judgment lead being worked from search hit to collection. The stages, the
facts each stage needs and the checks that let a deal move on are in
`config/deal_stages.yaml`. Each deal is one YAML file in `data/private/deals/`, which is
git-ignored because deals name real debtors.

## Rules

- **Facts need a source.** `set` refuses a fact without `--source`, which can be a ref, a URL
  or a document. Every change is logged on the deal along with the old value.
- **Decisions are Brandon's.** `decide` needs `--by`. Go/no-go and the offer price are never
  set by the tools or by Claude.
- **Nothing is defaulted.** A null setting (such as `min_net_equity`), a missing fact, a
  missing decision, or a state whose licensing is null in `config/action_gate.yaml` all
  **block** a check. They never pass it.
- **A deal advances only when every check of its stage passes.** `advance` says which checks
  are failing or blocked.
- **Index facts are leads, not proof.** `new` prefills facts from the search index with the
  source `index:<judgment_ref>`. These include `fjc_amount`, parcel value and grades. The FJC
  amount is never treated as `amount_confirmed`, which needs the court's judgment
  (`amount_source_kind: court_document`).
- **Every open deal is watched.** `equity.watch`, which also runs after every index build,
  adds each open deal's debtor ref and parcel to the watchlist, so a new deed, mortgage or
  bankruptcy on them shows up in the alerts.
- The workflow is labelled **DRAFT** until Brandon approves `config/deal_stages.yaml`.
  Scores on a deal follow the same rules as everywhere else: they are DRAFT, they are for
  recovery only, and they are never a consumer report.

## Commands

```bash
uv run python -m equity.deals new <judgment_ref> [--id slug] [--parcel <parcel_uid>]  # from the index
uv run python -m equity.deals set <id> <fact> <value> --source <ref|URL|doc> [--note ..]
uv run python -m equity.deals decide <id> go true --by Brandon
uv run python -m equity.deals deadline <id> renewal 2027-05-01 --source "<rule or doc>"
uv run python -m equity.deals check <id>      # this stage's checks: pass / fail / blocked
uv run python -m equity.deals advance <id>    # moves on only if every check passes
uv run python -m equity.deals board           # every deal by stage
uv run python -m equity.deals next [--days 180]   # deadlines due, and what blocks each deal
uv run python -m equity.deals show <id>       # facts, sources, deadlines, decisions, log
uv run python -m equity.deals pacer [--out data/private/deals/pacer-list.md]
uv run python -m equity.deals drop <id> --reason "<why, with the source>" --by Brandon
uv run python -m equity.deals reopen <id> --by Brandon
uv run python -m equity.deals liens <id> --from-index [--our-lien <instrument_uid>]
uv run python -m equity.deals lien <id> <key> --kind mortgage --amount 91000 --source <ref|doc> \
    [--basis payoff] [--released] [--junior] [--recorded-on 1998-10-26] [--note ..]
uv run python -m equity.deals equity <id>     # net equity, or what blocks it
uv run python -m equity.deals packet <id|all> [--out-dir data/private/deals/packets]
```

`packet` is the one page for Brandon's go/no-go. It reads the deal file and decides nothing.
It shows the judgment; every check from `lead` through `decide`, whatever stage the deal is
at, so it's clear what is still unproven; the net equity computation; deadlines with days
left; the DRAFT rubric score if one is recorded (`set <id> rubric_score <tier> --source
<ledger entry>`, from the fact sheet and the `score-rubric` skill); the decisions; and every
fact with its source. Each packet carries the use note: recovery only, never a consumer
report. Packets name debtors, so write them under `data/private/`.

### Net equity

Net equity is **computed, never typed**. The `confirm_property` check calls
`deals.net_equity`; a `net_equity` fact set by hand is ignored. It is:

> parcel value − every open lien senior to ours − homestead protection

It is computed only from what the deal file records, and it **blocks** (never assumes zero)
until all of these hold:

- `parcel_value` is recorded (with `value_basis` and `value_tax_year`, shown beside it);
- `lien_search_complete` is `true`, sourced to the title search or the county land records.
  An empty lien list in the index proves nothing: many counties have no mortgage data loaded;
- homestead is settled: `homestead false`, or `homestead_protection` in dollars, sourced to
  the state's exemption statute;
- every open senior lien has an amount.

`liens --from-index` records what the index's lien stack (`equity.forensic --stack`) holds on
the deal's parcel, each with the source `index:<source_id>:<instrument_uid>`. "Open" there
means no recorded release was matched, so an old mortgage can show as open after it was paid:
mark it `--released` once a satisfaction is found. With `--our-lien`, seniority comes from the
stack's position. Without it, every open lien counts as senior, because our judgment isn't
recorded ahead of any of them. Lis pendens and court orders are logged but never netted,
since they aren't money liens. A lien recorded from another source (a payoff letter, a title
search) is never overwritten by the index. Amounts are `original` (the recorded face amount)
unless `--basis payoff`. An amortizing loan owes less than its face amount; a credit line or a
judgment with interest may owe more.

`drop` takes a deal off the board without deleting anything. The facts, sources and log
stay, the board lists the deal under "dropped" with its reason, and it leaves the watchlist,
`next` and `pacer`. Dropping is a decision, so it needs `--by`. `reopen` puts the deal back
at the stage it was dropped from.

`pacer` reads the deal files and fetches nothing. For each open deal, soonest deadline
first, it lists the court records (docket report, judgment) that would settle the facts
still open in the `confirm_judgment` and `clock` stages. It also lists the free court copies
already held, so they aren't bought twice, and a worst-case fee at PACER's $3 per-document
cap. Deals already ruled out (for example, satisfied) are listed apart. The fees and the
fact-to-document map are in `config/deal_stages.yaml` under `pacer`.

Values are parsed as YAML: `true`, `false`, `null`, numbers, and dates as `2026-01-02`.

## Stages

| Stage | Owner | Passes when |
|---|---|---|
| lead | tools | collect grade A–D; parcel value ≥ `min_parcel_value` |
| confirm_judgment | claude | amount from the court document ≥ `min_amount`; debtor liable; not satisfied; not on appeal |
| confirm_debtor | claude | entity status recorded; no bankruptcy; identifiers ≥ `min_identifiers` |
| confirm_property | claude | title owner is the debtor; no transfer after the judgment; computed net equity ≥ `min_net_equity` |
| clock | claude | days left to enforce ≥ `min_days_left`; lien recorded (yes or no) |
| licensing | brandon | the state's licensing in `action_gate.yaml` is `licensed` or `not_required` |
| decide | brandon | decision `go: true` and an `offer_price` |
| acquire | brandon | assignment of judgment filed |
| enforce | attorney | outcome paid, settled or written off |
| closed | brandon | — |

Outreach to a judgment holder starts from `docs/templates/creditor_outreach.md`. It needs
attorney review before first use.
