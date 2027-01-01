# Extra sources for the weekly match

One file per run, named after its key in `STATES` (`src/equity/matching/resolve.py`), such as
`debtors/FL.yaml`, `courts/UT.yaml` or `owners/PA-ALLEGHENY.yaml`. Each is added to that run's own
list when the matcher starts. A mistake (an unknown run, a source the run already reads, a missing
`doc_types`) stops the matcher with the file's name.

`debtors/<RUN>.yaml`:

```yaml
sources:
  xx.county.recorder_index: [JUDGMENT_LIEN, TAX_LIEN_FEDERAL]  # only these are debts
  xx.county.delinquent_taxes: all                              # every record is a debt
```

A recorder index also holds deeds, mortgages and releases, and a release names a debtor too, so
name the document types that are debts. Use `all` only for a list that holds nothing but debts.
Every debtor source also needs its kind in `config/debt_kinds.yaml`.

`courts/<RUN>.yaml` (sources stored as court cases and judgments) and `owners/<RUN>.yaml`:

```yaml
sources:
  - xx.county.parcels
```

A source named here is also built by the hosted loader (`equity.lake.match_run_sources`) until its
load is finished, so do not add one that a session is still loading.

`waiting.yaml` holds debt lists already chosen for a run whose code is not on main yet. No run reads
it. Once they are registered, `uv run python -m equity.match_wiring promote` moves them into
`debtors/`.
