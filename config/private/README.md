# Private configuration (git-ignored)

Everything in this folder except this README is ignored by git. The repository is public.

Put business-specific settings here, for example `buyer.yaml`:

```yaml
target_states: [XX, YY]          # states the buyer enforces in
min_judgment_amount: 0           # smallest file worth buying
min_judgment_age_years: 0        # e.g. older than ~2 years
judgment_kind: commercial        # commercial | consumer | any
```

Phase 5 reads this file if present and filters the ranked CSV. Nothing in tests depends on it.

## Suppression lists (`suppression/`)

`equity.suppression` reads three optional CSV files here, each with a `name` column (other
columns, such as `zip5`, `added_on` and `reason`, are kept for the record):

- `protected_person.csv`: people shielded by Daniel's Law (NJ) or a judge or official address
  law (WI, RI, TX, MD, IL)
- `do_not_contact.csv`: people who asked not to be contacted
- `deletion_request.csv`: people who asked for their records to be deleted

Every CSV export drops rows whose person-name columns match a listed name (word order,
punctuation and middle initials ignored), and the action gate blocks those debtors. With no
`suppression/` folder, nothing is checked and the gate blocks every row as
`suppression_not_checked`; an empty folder counts as checked with nobody listed.

## Ledger settings (`ledger.yaml`)

`equity.ledger metrics` reads an optional `hurdle_rate` here (annual, as a decimal, e.g.
`0.15`). With no file or no key, nothing is reported against a hurdle. The ledger itself lives
in `data/derived/ledger/` (docs/ledger.md).
