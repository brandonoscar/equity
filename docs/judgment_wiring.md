# County judgment indexes in the weekly match

A recorder or clerk index holds a county's recorded documents: deeds, mortgages and releases
alongside judgments, abstracts of judgment and state and federal tax liens. The weekly match
reads an index as a debtor source only for those four debt types, and only when the stored
records show that the party stored as the debtor is the one who owes.

`src/equity/match_wiring.py` keeps one decision per index in
`config/match_sources/judgment_indexes.yaml`. Its `write` step then puts the wired ones into
`config/match_sources/debtors/<RUN>.yaml`, between the BEGIN and END lines. Hand-written
entries in those files are left as they are.

```bash
uv run python -m equity.match_wiring measure
```

```bash
uv run python -m equity.match_wiring write
```

```bash
uv run python -m equity.match_wiring check
```

`measure` reads each unread index's load state. For a finished load it samples up to 15 load
parts spread over the plan, about 8 MB of the instrument, instrument_party and party tables,
and writes the verdict and the counts behind it. A sample is not the whole index: a rare
problem in parts that were not sampled can be missed.

## What counts as an index

An index is a source whose kind is `recorded_judgment_or_lien` in `config/debt_kinds.yaml`,
or one whose recorder config (`config/recorders/`) maps a code to one of the four debt types.
317 of them are read by no hand-written run entry, and each has a verdict.
`tests/test_match_wiring.py` fails when an index that no run reads has no verdict. That file
is the written list of exceptions.

## Verdicts (measured 2026-12-28, load states read again 2026-12-30)

| Verdict | Indexes |
|---|---:|
| Read by a run, for its debt types only | 70 |
| Not stored | 51 |
| Load unfinished (no `_counts.json` stored) | 65 |
| Load finished, not sampled yet | 30 |
| Dated by year only (`instrument_year`), which the match does not read | 12 |
| No debt records in the sample (deeds-only indexes) | 32 |
| No run reads an owner list for the county or the state | 23 |
| Debt records name no debtor (fewer than half do) | 16 |
| Held by hand, with the reason (PR 338's traps); Hamilton OH, paused | 15 |
| Debtor side fails a check (below) | 3 |

The first count called 69 loads unfinished and 71 indexes not stored. Some of that was wrong, because
it counted only the parts the state file names:

- **Finished before that day:** Forsyth NC (Dec 24) and Whatcom WA (Dec 23).
- **Finished since:** sixteen more, Erie NY among them. All eighteen are "not sampled yet": the
  sample needs the stored data, so run the line below where it can be read (about 150 MB). It is the
  only step between Erie's clerk index and the NY run.
- **Registered since:** twelve finished indexes from #472 (Dec 31), from Lassen CA to Washington UT. Not
  sampled yet either.
- **Stored after all:** twelve Washington archive indexes that keep only the year of a record.

```bash
uv run python -m equity.match_wiring measure --only ny.erie.clerk_index
```

`_counts.json` now decides, as it does in the matcher. Three indexes whose county gained an owner
list in the meantime are wired from their Dec 28 samples: Adams NE, Churchill NV and Cowlitz WA.

An unfinished load is left out on purpose: once a run reads a source, the hosted loader builds
it (`equity.lake.match_run_sources`). Wiring an unfinished load would start a load that nobody
asked for.

## Checks that the debtor is the debtor

These checks run on the sample's debt records (`debtor_side_problem`). A failed check keeps
the index out.

| Check | Fails when | Catches |
|---|---|---|
| Names a debtor | fewer than half of the debt records have a debtor | adapters that store every party as `other` |
| Names stored twice | over 5% of debtor names are `X X` | Edoctec TX counties (PR 338) |
| Creditor as debtor | over 10% of debtors are governments (with 10 or more debtors) | tax liens with the agency on the debtor side |
| Sides swapped | the debtor side has a larger share of governments than the creditor side | Fayette TX (PR 338) |
| Every defendant | over 20% of debt records name three or more debtors | Merrimack NH |
| Employer as debtor | over 60% of records with a company debtor also name a person (5 or more) | Volusia, Wakulla, Walton FL |

The limits are in `Limits` in `match_wiring.py`.

## Run choice

The run is the one that reads an owner list of the index's county, matched on the state and
county token in the source id. If no run does, it is a run that reads the state's statewide
owner list. When several runs qualify, the run named after the state comes first, then its
`-COUNTIES` run, then the run with the fewest owner lists. A county index is never put in a
run built for one city or one list, such as NY-NYC-LIENSALE.

## Held by hand (PR 338)

- `fl.volusia`, `fl.indian_river` and `fl.osceola` list every defendant as a debtor.
- The Edoctec TX counties store each name twice: Camp, Comanche, Falls, Hardeman, Lampasas,
  Llano, Washington, Coryell and Mitchell. Fixing that needs an adapter fix and a reload.
- Fayette TX has its sides swapped, and Donley TX found no match.

## Not checked

- The sample: the counts come from 15 parts at most, not the whole index.
- Party addresses: recorder index parties have none, so a person matched from an index gets at
  most grade C from the name alone, unless the record names the parcel.
- A wired index whose owner list is a statewide roll. Those runs read every county's owners,
  so a match is a same-name lead, not proof.
