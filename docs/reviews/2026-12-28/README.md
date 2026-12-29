# Independent review of PRs 357, 381, 386 and 400 (2026-12-28)

These four PRs decide which debts attach to which owners. One reviewer read each PR's diff
and checked its claims. It wrote tests, using invented names only, that fail where the code
is wrong, and ran the full suite on the PR head. I then re-ran every failing test myself, on
the PR head and on its base: each result below is reproduced.

- **Detailed reports:** `pr357.md`, `pr381.md`, `pr386.md`, `pr400.md` (code lines, fixes,
  claims checked).
- **Tests:** `pr*_tests.py.txt`. To run one, copy it into `tests/` as `test_prNNN_review.py`
  on the PR's branch; `pr400_tests_passing.py.txt` goes beside the PR 400 file as
  `test_pr400_review_ok.py`. They are stored as `.txt` so this branch's checks don't collect
  them.

## Full suite on each PR head

Every head passes: no PR breaks an existing test. The bugs below are cases no test covered.

| PR | Passed | Skipped | Failed |
|---|---|---|---|
| 357 | 7,273 | 1 | 0 |
| 381 | 7,498 | 1 | 0 |
| 386 | 7,515 | 1 | 0 |
| 400 | 7,527 | 1 | 0 |

## Bugs, most severe first

"New" means the PR's own code introduces it; the base passes the same test.

### PR 400: find a debtor's property in other states (8 failing tests)

1. **New: foreign mailing addresses become false B matches.** When the printed state is not
   a US code, the new ZIP fallback guesses the state from the ZIP, and addresses carry no
   country. An owner mailed to Tokyo ("TO", 10601) is filed under New York, so a New York
   debtor of the same name in ZIP 10601 gets a review match on a stranger's lot. In the
   NY/PA index, 1,892 of 2,489 rows with an odd two-letter state and a 5-digit ZIP would be
   routed this way.
   - Test: `test_a_foreign_mailing_address_is_not_routed_into_a_us_state`.
2. **New: one lot counted twice under two parcel ids.** In-state lookup rows are added even
   for counties the run's own owner lists cover. NY's local rolls and statewide layer share
   no parcel id, so a debtor's 1 parcel worth 90,000 becomes 2 parcels worth 180,000.
   - Test: `test_a_lot_the_runs_own_list_holds_is_not_added_again_under_another_id`.
3. **The gate passes when a source's first build never finished.** It is reported as
   not_built, never as never_built, and the gate ignores not_built. The PR says such a run
   is held.
   - Test: `test_a_source_never_in_the_lookup_holds_the_run`.
4. **A dropped run's manifest keeps its sources loaded.**
   - Test: `test_a_source_no_run_reads_any_more_is_not_loaded`.
5. **Joint and trust names are never loaded for name-and-ZIP links.** The filter compares
   whole raw names before they are split.
   - Tests: `test_a_joint_owner_elsewhere_...`, `test_a_joint_debtor_meets_...`.
6. **A lot mailed out of state is invisible to its own state's other runs**, so a debtor
   living there is missed.
   - Test: `test_another_runs_lot_mailed_out_of_state_is_found_at_its_property_address`.
7. **A run is held for a source just added to it**, because the coverage comes from last
   week's lookup.
   - Test: `test_a_run_is_not_held_for_its_own_new_source`.

### PR 381: stop merging strangers who share a name (8 failing tests, 4 new)

1. **New: a father and son on one record become one person.** The same-record and same-case
   rules key on a name that drops JR and SR. So "X" at one address and "X JR" at another, on
   one judgment, merge, and the one person owes both debts. In NY/PA the 83 records naming
   a name with and without a suffix are all at one address, so this has not happened there
   yet.
   - Test: `test_father_and_son_listed_on_one_record_at_two_addresses_are_two_people`.
2. **New: a JR and an SR anywhere in a merged group strip every no-suffix record of the
   group, companies included.** A clash is decided for the whole group, not at the shared
   address. Two no-suffix liens at the son's own address become two people, and a
   company's two liens at one address become two companies.
   - Tests: `test_no_suffix_records_at_the_sons_address_after_a_joint_case` (new),
     `test_no_suffix_record_with_only_the_son_joins_the_son`,
     `test_a_company_at_one_address_is_not_split_by_a_father_and_son`.
3. **New in effect: the merge stops after 12 passes.** The cap is old, but this PR makes it
   reachable. A chain of more than about 13 links is cut (20 liens linked by shared parcels
   come out as 7 people), and some person ids point at another person.
   - Tests: `test_a_long_chain_of_shared_parcels_is_one_person`,
     `test_every_person_id_is_its_own_person`,
     `test_a_landlord_with_moving_addresses_is_one_person[8]`.
   - Fix: loop until nothing changes.
4. **Old: "II" and "2ND" never meet**, and ZIP 00000 counts as a real ZIP (912,920 NY/PA
   addresses carry it).

### PR 386: hold the weekly upload when data is missing (6 failing tests, all new)

1. **An accepted gap still holds the run whenever any house sells.** Any missing source that
   is not a debt source makes every lost match with a changed owner count as "source
   missing". So listing an owner list or bankruptcy feed as accepted does not unblock it.
   That covers 5 of the 11 gaps in the PR's table.
   - Test: `test_an_accepted_gap_does_not_hold_a_run_whose_only_loss_is_a_house_sold[...]`.
2. **An owner list that finishes empty uploads with its matches gone.** "Now empty" is
   checked for debt sources only, and one county's loss stays under the 50% collapse check.
   - Test: `test_an_owner_list_now_empty_holds_the_run`.
3. **The first comparison against a run stored before this PR holds an unchanged run that
   has lis pendens.** The old-run fallback lacks lis pendens.
   - Test: `test_an_old_stored_run_with_lis_pendens_and_nothing_changed_passes`.
4. **`--accept` as the PR says to wire it:**
   - An empty value exits 2, so every lane would fail every week.
   - Placed before the states, it swallows them, so the run does nothing and exits 0.
   - Tests: `test_an_empty_accept_input_does_not_fail_the_lane`,
     `test_accept_before_the_states_does_not_swallow_them`.

Held: the gate fails closed (a held run uploads nothing), and the thresholds behave as
stated.

### PR 357: tighten the two weakest pair rules (8 failing tests, 2 new)

All six are in `person_at_org_owner_mailing`, a review-only rule, so none of them makes a
wrong automatic match.

1. **New: the mail-drop cap counts name spellings, not people.** Two people at one home, each
   with a joint string and a middle initial, count as six "debtors", so their own family LLC
   loses its lead.
   - Test: `test_two_people_with_name_spellings_are_not_a_mail_drop`.
2. **New: a surname on the trade-word list (LODGE, TOWN, BANK, MARKET) makes a person a
   business.**
   - Test: `test_a_surname_on_the_trade_word_list_is_still_a_person`.
3. **Gaps main also has:**
   - PMB and "#" mailbox stores are not mail drops (the NY/PA index holds 7,584 PMB lines).
   - "CO-TRUSTEES" reads as a company form.
   - A shared first name passes the shared-word escape.
   - "COMMONWEALTH OF" is not a public owner.

## Not checked

The before-and-after numbers in each PR body: they need the lake and a weekly run, which
the 2 GB download cap ruled out.
