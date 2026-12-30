# Trial of the weekly match with every open matcher PR (2026-12-28)

21 of the 85 match runs, on one machine, on stored data. Nothing was published, no stored data changed
and `match.yml` stayed off. Each run was done twice on the same files: with main (`67489bc1`), and with
20 open PRs merged together: 331, 338, 353, 354, 357, 361, 368, 381, 384, 386, 388, 390 to 394, 397,
399, 400 and 416 to 418. Five owner lists that 353 repeats from main were taken out so it would start.
The 21 are the runs whose files fit in a 2 GB download. All 42 runs finished.

## Result

Counting a match once even if several runs find it, confirmed matches go from 4,624,807 to 2,100,905.
The debts behind them go **up**, from 253,113 to 279,832.

- **The fall is governments.** 2.75 million of Collin County's old confirmed matches were the State of
  Texas and its cities, each tax bill matched to thousands of state parcels. PR 416 refuses them.
- **The rise is tax lists:** 24,639 debts on 11 Texas tax rolls, 1,852 in Juneau and Kodiak AK, 904 in Shasta,
  El Dorado and Lassen CA, 75 in Morgan UT.
- **473 of the new debts are EPA orders.** See below.

| Run | Confirmed before | Confirmed after | After, EPA orders | Review before | Review after |
|---|---:|---:|---:|---:|---:|
| LA-EBR | 0 | 0 | 0 | 7,591 | 7,591 |
| AZ-COCHISE | 11,291 | 11,290 | 0 | 388,137 | 388,134 |
| NH | 11 | 54 | 43 | 739 | 667 |
| AZ-PIMA | 0 | 0 | 0 | 27,387 | 17,562 |
| TX-BEXAR | 2,360 | 9,842 | 7,485 | 360,798 | 120,797 |
| AK | 112 | 2,043 | 79 | 1,981 | 2,580 |
| TX-SABINE | 13,332 | 20,817 | 7,485 | 361,461 | 121,435 |
| TX-COLLIN | 3,095,083 | 349,235 | 7,485 | 542,226 | 149,224 |
| TX-REAL | 3,297 | 242,952 | 7,485 | 361,199 | 151,307 |
| RI | 118 | 234 | 117 | 4,834 | 824 |
| VA-RICHMOND | 19,838 | 19,825 | 13 | 18,949 | 18,922 |
| LA-LAFAYETTE | 2 | 36 | 34 | 12 | 12 |
| UT | 70,676 | 72,766 | 1,953 | 58,476 | 57,663 |
| NJ-MONMOUTH | 33 | 54 | 20 | 329 | 111 |
| PR | 3 | 31 | 28 | 25 | 19 |
| CA | 113,623 | 115,058 | 511 | 10,103 | 9,591 |
| PA-WASHINGTON | 32,423 | 32,161 | 5 | 34,457 | 33,219 |
| NV-WASHOE | 10 | 151 | 141 | 21,700 | 1,662 |
| MD-PRINCE-GEORGES | 70,643 | 72,118 | 1,475 | 1,972 | 456 |
| TX-DENTON | 1,215,737 | 1,205,200 | 7,485 | 1,132,356 | 831,363 |
| DE | 97 | 811 | 714 | 7,337 | 2,562 |

The five Texas runs each read the whole state's parcels, so the same matches are in all five.

## Matches lost

Added up over the 21 runs, so a match that five Texas runs lose counts five times:

| Cause | Confirmed | Review |
|---|---:|---:|
| The debtor is a public body (416) | 2,771,602 | 1,405,722 |
| The debtor is the debt's own creditor (416) | 74 | 38 |
| `person_at_org_owner_mailing` | 0 | 80,851 |
| `person_name_change_address` | 0 | 791 |
| Other person-name rules (73 confirmed and most of the review, Utah) | 73 | 233 |

The two named rules are the ones 357 tightens. That was not proved with a run without 357.

## Matches gained

| Cause | Confirmed | Review |
|---|---:|---:|
| A debt main does not list | 276,659 | 60,101 |
| A debt main already lists (918 confirmed in CA, 231 in UT, 1 in TX-COLLIN) | 1,150 | 930 |

Utah and California were run a third time without 384. In Utah it lost 73 confirmed person matches, gained none,
and moved 61 more down to review and 43 up. Part of those
moves is noise: the matcher breaks some ties at random (item 7). In California it changed nothing. This is the trust-string bug in
`2026-12-28-name-prs.md`.

## Fix before the weekly match is switched on

1. **EPA orders count as open debts (338).** The list does not say which penalties were paid, and most are
   old: 281 of the 362 confirmed in Texas are over ten years old. They are almost every new confirmed match in
   NH, RI, LA-LAFAYETTE, NJ-MONMOUTH, PR, NV-WASHOE, MD-PRINCE-GEORGES and DE. One order matched 1,127
   parcels. Owner's ruling, 2026-12-29: keep them in review. Done in #432.
2. **353 stops the matcher from starting** on current main. Drop its five repeated lists.
3. **384 loses real people.** Hold it, and 390 which contains it.
4. **Three mistakes in 416, found here and fixed there:** a plaintiff who lost and owes the judgment, one
   party of a case with a judgment each way, and an owner printed together with the IRS were all refused as creditors.
5. **Texas tax rolls name their parcel, and the TX-REAL run ignores it.** With `parcel_on_lien` on, 5,254 more
   debts are confirmed (26,748 to 32,002) and no match is lost. One line in `STATES["TX-REAL"]`.
6. **A judgment is given every debtor of its case.** `_court_debtors` reads the case's parties, not
   `judgment_obligor`, so in a case with several judgments one can be put on the wrong person. Main does this
   too. Seen in Washington County PA; not counted.

7. **Some matches flip between confirmed and review from run to run.** When an owner's name matches both as a person
   and as a trust under one rule, `_match` keeps either at random. Main does this too: 40 of Utah's matches
   differed between two runs of the same data. Break the tie by name variant, then key.

## Not checked

- The other 64 runs, including Florida, New York, Ohio and Georgia.
- The national owner lookup (400): these runs were made without it, so no property in other states was added.
- The upload hold (386): nothing was compared with the results in storage. "Before" is main's code on today's
  files, not last week's stored output.
- Whether the new matches are right, against deeds or a hand check. The causes above are counted from the
  runs' own output.
- 416's fixes were made during the trial. PA-WASHINGTON was run again with all of them. The other runs refuse the same
  public bodies under the final rule, but their "own creditor" refusals were not rerun.
