# Purchase and recovery ledger (`equity.ledger`)

A private, append-only record of what the business paid for each claim, what it spent, what came
back and what the owner decided, with plain arithmetic over it. No AI, no scores, no model:
every number in a report is a sum, a ratio or a rate solved from the events the owner entered.

## Where the data lives

Ledger data names debtors, sellers and prices, so it is never committed. It lives beside the
contact log of `equity.lead_export`, under `data/derived/` (git-ignored by `/data/`):

| Path | What |
|---|---|
| `data/derived/ledger/ledger.jsonl` | every event, one JSON line each, append-only |
| `data/derived/ledger/tapes.jsonl` | imported loan tapes, one line per tape row, kept apart |
| `data/derived/ledger/reports/` | CSVs written by `metrics`, `compare` and `list --csv` |
| `config/private/ledger.yaml` | owner settings (git-ignored by `config/private/*`) |
| `config/private/<name>.yaml` | a tape's column mapping (any private path) |

New ledger files are created owner-only (0600 on POSIX); `uv run python -m equity.security
check` covers the folder. `--dir` points every command at another folder (tests use `tmp_path`).
Report CSVs are regenerable; the retention rule of `equity.security prune` applies to them like
any CSV under `data/derived/`. The JSONL files are not CSVs and are never pruned.

## Events

```
uv run python -m equity.ledger add <kind> --claim <key> [fields] [--ref <ref>] [--note ...]
```

`--claim` is the owner's own key for the file (any label). `--ref` cites the claim when one
exists: the judgment's `instrument_uid` or a case ref, so the file can be traced back to the
records. Amounts are dollars, zero or more; the kind gives the direction.

| Kind | Required | Optional | Counts as |
|---|---|---|---|
| `purchase` | `--date --amount --seller` | `--rights judgment,lien,assignment,other --debtor --state` | money out (invested) |
| `cost` | `--date --amount --category` | | money out (invested) |
| `receipt` | `--date --amount --source` | | money in |
| `remittance` | `--date --amount --payee` | | money out of recoveries (counsel, seller share, co-investor) |
| `mark` | `--date --amount` | | the owner's valuation, stored with `basis: owner_mark`; never cash |
| `deal` | `--date --status seen/bid/passed/bought` | `--reason --amount --seller` | deal flow, no money |
| `thesis`, `decision` | `--date --text` | | the owner's reasoning, no money |
| `due` | `--due-on --action renewal/revival/re-recording/other` | `--proof --done-on` | the calendar |
| `void` | `--corrects <id>` | | withdraws an event |

Corrections never edit a line. `add <same kind> --corrects ev-000012 --amount 650` writes a new
event that replaces ev-000012; the fields it leaves out are copied from ev-000012, so each line
stands alone. Only the newest event of a chain counts, a correction keeps the kind and the claim,
and an event can be corrected once (correct the newest one after that). `void` withdraws one.
To mark a due date done, correct it with `--done-on`.

## Commands

| Command | Does |
|---|---|
| `add <kind> ...` | validates and appends one event; prints the line written |
| `list [--claim] [--kind] [--all] [--csv PATH]` | events that count, by date; `--all` adds replaced ones and voids |
| `due [--until DATE] [--claim] [--all]` | the due dates the owner entered, soonest first, with days left; `--all` adds done ones |
| `metrics [--as-of DATE] [--settings PATH] [--out DIR]` | book, per-claim, concentration and cohort tables; CSVs `<name>_<as-of>.csv` |
| `import-tape CSV --map YAML --tape LABEL` | a loan tape into `tapes.jsonl` under a new import id |
| `compare --tape LABEL [--as-of DATE] [--out PATH]` | the tape's latest import row by row beside the ledger |

`due` computes no legal deadline: renewal, revival and re-recording periods wait on approved
state rules. It stores and sorts the dates the owner enters, each with a proof link.

## Metrics

Only effective money events dated on or before `--as-of` (default today, UTC) count.

- invested = purchase prices + costs; net cash = receipts - remittances; profit = net cash - invested
- MOIC = net cash / invested
- XIRR: the annual rate r with sum(flow / (1 + r) ^ (days since first flow / 365)) = 0, flows
  signed from the owner's side (purchase, cost, remittance out; receipt in). Solved by bisection
  on a fixed bracket (-99.9999% up to 1e9), so the same events always give the same rate; blank
  when there is no money both out and in, or no root.
- time to first cash = first receipt date - first purchase date, in days
- cash-on-cash (12m) = net cash dated in the 365 days ending `--as-of` / invested
- owner's mark: the latest `mark` per claim. `moic_with_owner_mark` = (net cash + mark) / invested
  and `xirr_with_owner_mark` adds the mark as money in on `--as-of`. Both are labelled as the
  owner's mark and never mixed into the cash-only columns.
- concentration: share of invested capital by debtor, state and seller (from the claim's latest
  purchase event; `(not entered)` when blank)
- cohorts: claims grouped by the quarter of their first purchase, with pooled metrics

A hurdle rate is an owner setting, never a default:

```yaml
# config/private/ledger.yaml
hurdle_rate: 0.15   # annual, as a decimal
```

With it, rows add `hurdle_rate` and `xirr_minus_hurdle`. Without it, nothing is reported against
a hurdle.

## Loan tapes

A tape mapping names, for each ledger field, the tape's column header:

```yaml
# config/private/tape_seller_a.yaml
columns:
  claim_ref: Case No        # matched against the refs the ledger's events cite
  debtor: Debtor
  state: ST
  balance: Balance
  price: Ask
  judgment_date: Judgment Date
date_format: "%m/%d/%Y"     # optional; ISO dates otherwise
```

Fields: `claim, claim_ref, debtor, state, county, seller, face_amount, balance, price,
judgment_date, last_payment_date, last_payment_amount`. Unmapped columns are kept as text under
`unmapped`. The same file under the same label is refused a second time. `compare` matches each
row to a ledger claim by `claim`, else by `claim_ref` (when exactly one claim cites it), and
writes `reports/tape_<label>.csv` with the tape's values beside the ledger's purchase price,
invested capital, net cash, owner's mark and latest deal status.
