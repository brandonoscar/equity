# Bank pools

A list of the open judgments that one bank holds, counted under the bank's old names too and
across every loaded court. Use it to offer a bank one cash price for 20 or more of its old
judgments. The largest banks stay hidden from single leads (decided 2026-12-15, see
`equity.big_creditors`). This list is separate from those leads and changes nothing in them.

```bash
uv run python -m equity.bank_pools fetch <source> ... --out data/derived/bank_pools/lake --budget-gb 2
uv run python -m equity.bank_pools pools --lake data/derived/bank_pools/lake --exclude <held.csv>
```

`fetch` copies the current rows of the seven court tables it reads (`judgment`,
`judgment_event`, `party`, `court_case`, `judgment_obligor`, `claim_holder`, `case_party`) from
storage. It reads the tables in the order given and stops before the next one would go over
the budget. Each table counts at its full stored size. Storage bills downloads, so a larger
budget needs the owner's yes.

`pools` writes three files to `data/derived/bank_pools/` (git-ignored, because they name
debtors):

| File | One row per | What it holds |
|---|---|---|
| `banks.csv` | bank | counts by status, amount left, counties, oldest and newest, the names printed, `check` notes |
| `pools.csv` | bank with `--min-open` (20) or more open on the record | the same columns |
| `judgments.csv` | judgment | bank, status, court, docket, entered, age, amount, left, debtors |

## How it reads

- **Which bank.** For the largest banks (FDIC, $10B+), the creditor's printed name is matched
  to `config/big_creditors.json`. That list includes up to ten former names, the holding
  company and every bank that merged in, so a judgment won by Wachovia counts in Wells
  Fargo's pool. If a smaller bank uses the same name, the judgment stays in the pool and
  `check` says so. If the name belongs to two of the largest banks, it gets its own line
  marked "can't tell". All other banks are grouped by printed name only, because their old
  names are not known here. A name that a smaller bank shares with one of the largest stays
  on its own line, and `check` names the large bank it may be. Insurers and trusts suing
  through a bank as trustee are flagged or left out. Debt buyers, funding companies,
  governments and people are left out.
- **Who holds it.** Where the court records the holder (`claim_holder`), that holder is used,
  read the same way as `equity.creditor_contacts`. Where the court records only the parties,
  the plaintiff is used and `holder` says "plaintiff as filed". If a judgment was assigned
  and the court was not told, the assignment does not show.
- **Counted once** by the rules of `equity.creditor_contacts`: rows of one case that share a
  debtor or an amount count as one judgment, and so does the same exact amount on two dockets.
- **Status.**
  - `open_on_record`: the record shows no satisfaction or vacatur.
  - `cant_tell`: the court prints no satisfactions at all (Harris County JP is one), so the
    judgment may already be paid. It is never counted as open.
  - `unclear` and `ended`: as `equity.creditor_contacts` reads them.
  - `pool_if_unpaid` marks a bank that would reach the minimum if its `cant_tell` judgments
    were unpaid.
- **Left** is the amount minus any partial payment printed. It adds no interest or costs.
  There is no price: the buyer prices the pool.
- **Held already.** `--exclude` takes a private CSV with the columns `state,county,docket` for
  judgments the buyer already holds. Those are left out and counted in `held_already`. A cell
  can list several dockets separated by `/`. A docket matches however it is printed: spacing,
  dashes, leading zeros and a trailing type suffix such as `-NT` don't matter.

## What it does not cover

- **Recorder indexes.** In these sources, judgments are recorded documents (`instrument`)
  rather than court rows. They are not read yet. This includes West Virginia's county indexes
  and most of New York, Florida and Ohio.
- **Courts with no endings printed** give `cant_tell`, never `open`.
- **Old names of banks under $10B** are not joined.
