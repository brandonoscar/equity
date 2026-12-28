# Every match run, end to end

`tests/match_runs/` runs the matcher once for each of the 85 match runs
(`equity.matching.resolve.STATES`). Each run uses its own settings: its first debt list, read for
its own debt types and trimmed to debts first; its first owner list; and its `parcel_on_lien` and
`links` settings. It calls the matcher the way `python -m equity.matching.resolve --state RUN`
does. The sources hold no stored data, only seven planted cases (`tests/match_runs/world.py`,
pseudonyms only):

| Case | Planted | The run must |
|---|---|---|
| true_match | debtor and owner, same name, same address | auto `person_name_address` on that parcel, amount open |
| namesake | same name, other address and ZIP | no auto match |
| released | a release recorded against the debt | nothing open |
| vacated | a vacation of the judgment recorded against it | nothing open |
| parcel_on_lien | the debt names the parcel, at a different address (runs with `parcel_on_lien`) | auto `lien_names_parcel` |
| old_parcel | the debt names an old parcel number that a link renumbers (runs with both settings) | auto `lien_names_parcel` on the new number |
| joint | two owners of one parcel, one of whom owes | match the owner who owes, not the other |
| creditor | the city named as the debtor, owning a parcel at the debt's address | no match (**fails today**, below) |

`config/match_floors.yaml` sets, for each rule, how many runs it must fire in. The test fails
when a rule fires in fewer runs than its floor. It also fails when a floor is set below the
number of runs set up for its case, so a floor can't be lowered to let a break through.
`test_a_broken_rule_fails` breaks the person address rule, `parcel_on_lien` and the reading of
releases in turn, and shows the checks fail each time.

Time: 85 runs on 4 processes take about 75 seconds, about 3 seconds a run. Each run must finish
within `seconds_per_run` (20).

## Found

- **A creditor named as the debtor is matched.** In all 85 runs, CITY OF TESTVILLE as debtor
  gets an auto `org_name_address` match to the city's own parcel. The matcher has no rule
  against a government or the debt's own creditor on the debtor side. The test is marked
  `xfail(strict=True)`: it passes while the gap stays open, and fails the build once
  `resolve.py` closes it, so the mark must then be removed.
- **No run tests an old parcel number under its own settings.** No run reads parcel links
  together with `parcel_on_lien`; NY reads links only. The floor is 0 and rises when such a run
  is added. `test_an_old_parcel_number_follows_its_renumbering_link` shows the case works on OH
  with a link source added.
- Five runs (NV-WASHOE, LA-LAFAYETTE, NH, HI, PR) read no debt list of their own. Their cases
  are planted in the first national list, `us.sba.chargeoffs`.

## Lines for the owner (`src/equity/matching/resolve.py`)

Leave out of the `debtors` view any debtor party whose name is the instrument's own creditor,
or a government (for example `^(CITY|COUNTY|STATE|TOWN|VILLAGE|TOWNSHIP|BOROUGH) OF `,
`TREASURER`, `DEPARTMENT OF REVENUE`, `UNITED STATES`, `INTERNAL REVENUE SERVICE`). Then remove
the `xfail` mark from `test_no_run_matches_the_creditor_named_as_debtor`.

## Not checked

- Only each run's first debt list and first owner list. A run's other lists are read with the
  same rules but are not each planted.
- Court judgments (`courts`), writs, mortgages and deeds: the planted cases are recorded debts
  only.
- Real stored data: this set checks the rules, not the data. Counts on stored data are in each
  wiring PR.
