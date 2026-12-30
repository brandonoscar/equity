# Made-up towns: how many real links the matcher misses

`town.py` makes five towns from `config/fake_county_rates.yaml`: households, homes, rentals,
LLCs and trusts, an assessor roll that prints each owner the way rolls do, and recorded debts
that print each debtor the way court and recorder indexes do (nicknames, typos, middle names,
run-together surnames, old addresses, PO boxes, no address). Every name is invented. The town
knows which debtor owns which parcel, so the matcher (`equity.matching.resolve.run`, run on
the towns as one lake) can be scored exactly. `bugs.py` plants ten bugs, one at a time; each
must lower the score (`test_fake_county.py`, about a minute).

```bash
uv run python -m tests.fake_county.town --bugs
```

The rates are guesses, not measurements, so the numbers below describe these towns, not a
real county. They show where misses come from, and that the tests would catch each planted
bug.

## Measured on main, 2026-12-30

Five towns, 220 households each (1,100 households, 458 true debtor-to-parcel links), about a
minute.

| Town | True links | Found | Missed | Auto | Wrong auto | Wrong review | Score |
|---|---:|---:|---:|---:|---:|---:|---:|
| tidy | 76 | 60 | 21% | 37 | 0 | 0 | 0.638 |
| joint | 127 | 83 | 35% | 39 | 0 | 0 | 0.480 |
| movers | 96 | 55 | 43% | 20 | 0 | 0 | 0.391 |
| companies | 66 | 49 | 26% | 33 | 0 | 0 | 0.621 |
| messy | 93 | 62 | 33% | 22 | 0 | 4 | 0.441 |
| all | 458 | 309 | 33% | 151 | 0 | 4 | 0.500 |

**Read the headline with the rates.** The miss rate mostly restates how often the YAML says a
debt carries no address, an old address or a PO box: of the 279 links whose debt prints the
debtor's current home address (`at_home`), 16 are missed (6%). Move `debtor_at_home` and the
headline moves nearly one for one. Named family trusts are 12 of the misses; whether a
personal debt reaches trust property is a legal question, not a matching one.

Misses by what the true link carries (a link can carry several):

| Trait | True links | Missed |
|---|---:|---:|
| at_home | 279 | 16 (6%) |
| company | 22 | 1 (5%) |
| company_form | 4 | 1 (25%) |
| joint_second | 111 | 38 (34%) |
| last_first | 112 | 40 (36%) |
| middle_full | 27 | 18 (67%) |
| names_parcel | 44 | 3 (7%) |
| nickname | 16 | 4 (25%) |
| no_address | 44 | 40 (91%) |
| old_address | 78 | 55 (71%) |
| po_box | 57 | 38 (67%) |
| spacing | 28 | 13 (46%) |
| spelled_out | 40 | 5 (12%) |
| trust_named | 13 | 12 (92%) |
| trust_tr | 19 | 7 (37%) |
| typo | 14 | 8 (57%) |
| unit | 27 | 0 (0%) |

Each planted bug, alone:

| Planted bug | Score (base 0.500) |
|---|---:|
| suffix_ignored: JR and SR no longer keep a father and son apart | 0.497 |
| trust_words_kept: TR, TRUSTEE and TTEE stay in the name key | 0.496 |
| no_name_variants: joint names (SMITH JOHN & MARY) are not split into each person | 0.317 |
| street_words_unread: STREET and ST are no longer one word in an address | 0.461 |
| nicknames_unread: BILL is no longer read as WILLIAM | 0.487 |
| typo_rule_off: a one-letter typo in a name at the same address is not caught | 0.493 |
| middle_rule_off: a middle name against its initial at the same address is not caught | 0.491 |
| unit_rule_off: an address with an APT is not the same building | 0.484 |
| lien_on_parcel_off: a debt recorded against a parcel does not link to its owner | 0.462 |
| worst_rule_wins: when several rules match a pair, the weakest one decides | 0.394 |

What the misses are:

- **No address on the debt, an old address, a PO box:** 91%, 71% and 67% missed. With only a
  name the matcher keeps nothing (a name alone in a state is grade C, never matched); a ZIP
  gives a review match only when the PO box is in the owner's ZIP.
- **Named family trusts** (`THE ZORVAN FAMILY TRUST`): 92% missed. No person is named.
- **Typos, nicknames, a middle name in full:** the near-name rules need the same address.
- **Four wrong links, all review:** households that share a surname (`surname_shared`) and
  same-name twins in one ZIP. No wrong link was auto.

Limits, from the review of this harness:

- Wrong links are few by construction: only twins, juniors and shared-surname households can
  collide, and every roll owner but the absentee ones (`owner_absentee`) lives in town. Zero
  wrong auto links says little about false positives in a real county.
- Some bugs lower the score by a few links only (`suffix_ignored`, `typo_rule_off`,
  `trust_words_kept`). The towns are seeded, so the test does not flip at random, but a rate
  or seed change can: rerun `--bugs` after changing either.
- `trust_words_kept` scores a `SURNAME GIVEN TR` owner matched auto as right, because the
  matcher's name key drops TR and the roll owner is the debtor as trustee. A named trust's
  settlor (`... FAMILY TRUST`) only reaches review, as `resolve.py` says.
- `company` links are landlords' LLCs only (22 links).
