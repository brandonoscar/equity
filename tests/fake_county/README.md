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

| Town | True links | Found | Missed | Auto | Wrong auto | Wrong review | Score |
|---|---:|---:|---:|---:|---:|---:|---:|
| tidy | 51 | 47 | 8% | 23 | 0 | 0 | 0.686 |
| joint | 68 | 49 | 28% | 21 | 0 | 0 | 0.515 |
| movers | 54 | 25 | 54% | 7 | 0 | 1 | 0.292 |
| companies | 73 | 46 | 37% | 25 | 0 | 0 | 0.486 |
| messy | 72 | 41 | 43% | 13 | 0 | 1 | 0.372 |
| all | 318 | 208 | 35% | 89 | 0 | 2 | 0.465 |

Misses by what the true link carries (a link can carry several):

| Trait | True links | Missed |
|---|---:|---:|
| company | 10 | 2 (20%) |
| joint_second | 73 | 19 (26%) |
| last_first | 91 | 35 (38%) |
| middle_full | 19 | 10 (53%) |
| names_parcel | 13 | 0 (0%) |
| nickname | 7 | 4 (57%) |
| no_address | 42 | 39 (93%) |
| old_address | 53 | 40 (75%) |
| plain | 56 | 0 (0%) |
| po_box | 35 | 23 (66%) |
| spacing | 22 | 8 (36%) |
| spelled_out | 26 | 1 (4%) |
| trust_named | 11 | 8 (73%) |
| trust_tr | 15 | 7 (47%) |
| typo | 8 | 6 (75%) |
| unit | 19 | 0 (0%) |

Each planted bug, alone:

| Planted bug | Score (base 0.465) |
|---|---:|
| suffix_ignored: JR and SR no longer keep a father and son apart | 0.462 |
| trust_words_kept: TR, TRUSTEE and TTEE stay in the name key | 0.462 |
| no_name_variants: joint names (SMITH JOHN & MARY) are not split into each person | 0.253 |
| street_words_unread: STREET and ST are no longer one word in an address | 0.421 |
| nicknames_unread: BILL is no longer read as WILLIAM | 0.462 |
| typo_rule_off: a one-letter typo in a name at the same address is not caught | 0.464 |
| middle_rule_off: a middle name against its initial at the same address is not caught | 0.451 |
| unit_rule_off: an address with an APT is not the same building | 0.456 |
| lien_on_parcel_off: a debt recorded against a parcel does not link to its owner | 0.440 |
| worst_rule_wins: when several rules match a pair, the weakest one decides | 0.358 |

What the misses are:

- **No address on the debt, an old address, a PO box:** 93%, 75% and 66% missed. With only a
  name the matcher keeps nothing (a name alone in a state is grade C, never matched); a ZIP
  gives a review match only when the PO box is in the owner's ZIP.
- **Named family trusts** (`THE ZORVAN FAMILY TRUST`): 73% missed. No person is named.
- **Typos, nicknames, a middle name in full:** the near-name rules need the same address.
- **Two wrong links, both review:** a son whose debt dropped his JR, matched to his father's
  home by the middle-initial rule; a different person with the same name in the same ZIP.
  No wrong link was auto.
