# Could a mortgage we can't place be on this property?

Equity is a value less the mortgages on the property. Some recorded mortgages name no parcel, so
"no mortgage found" can be wrong. `equity.mortgage_search` answers two questions, and only the
first decides whether equity is claimed.

1. **The county** (`v_mortgage_search`): are at least 95% of its mortgages tied to a parcel? Only
   then does `equity_est` get a figure. This line is the owner's and is unchanged.
2. **The property** (`v_parcel_equity.mortgage_check`): could any mortgage that names no parcel be
   on this one?

| Answer | Meaning |
|---|---|
| `searched` | none of them could be, by the rule below |
| `possible_mortgage` | at least one could be. `possible_by_address`, `possible_by_lot` and `possible_by_owner` count them; `v_possible_mortgages` lists them (filter on `parcel_uid`) |
| `unknown` | it can't be told: no street address or owner name is loaded for the property, or too few of the county's mortgages print an address |

`mortgages_anywhere` is the number of the county's mortgages that print neither an address nor a
borrower's name. They could be on any property, so the number is shown beside every answer.

## The rule

A mortgage with no parcel, and no release that cites it, could be on a property when:

- **Address.** It prints the same street name and overlapping house numbers (1625-35 covers 1625 to
  1635). It is ruled out only by a direction (N, S) or a unit that both print and that differ. The
  street's type (ST, AVE) is not compared.
- **Owner's name.** Its borrower has the same `name_key` as an owner on the roll, now or before, or
  as anyone on a deed or mortgage already tied to the property. Two words or more.

- **Lot.** Its legal description could mean the property's lot, in a county whose parcel numbers
  hold the lot (`config/parcel_lots.yaml`; Indian River FL today). See "By lot" below.

Any one is enough. Exact rules, no guess and no score.

`searched` also needs 95% of the county's mortgages to be tied to a parcel or to print an address,
because a name alone misses too many (below).

## What was measured (2026-12-28)

**The test.** Take mortgages that have a parcel number, hide the number, and see whether the rule
still lists each one for its own property. A miss is the error that matters.

| County | Hidden | Caught | By address | By owner's name |
|---|---|---|---|---|
| Philadelphia (every stored file) | 42,283 | **99.80%** | 98.64% | 87.61% |
| Indian River FL (every stored file) | 10,000 | **99.19%** (96.88% by lot) | none printed | 86.44% |
| Hamilton OH (795 of 20,834 files) | 10,000 | 40.81% | none printed | 40.81% |

Hamilton's share is low partly because the sample holds few of the earlier deeds that name past
owners.

**The answers.**

| County | Properties | `searched` | `possible_mortgage` | `unknown` | Tied or print an address | Anywhere |
|---|---|---|---|---|---|---|
| Philadelphia | 583,739 | **271,947 (46.6%)** | 311,297 | 495 | 99.89% | 96 |
| Indian River FL | 95,209 | 0 | 70,264 | 24,945 | 72.5% | 27 |
| Hamilton OH (sample) | 419,445 | 0 | 38,512 | 380,933 | 33.7% | 538 |

Of Philadelphia's 271,947, there are 125,786 with no mortgage on record at all. The other 146,161
have one tied to them, and Philadelphia prints no loan amount, so their equity stays unknown either
way.

## By lot (`equity.legal_lots`)

Indian River prints no address on a mortgage, but 98.9% of the unplaced ones print a legal
description, and the county's parcel numbers hold the section, subdivision, block and lot. The
county's own tied records say which subdivision a printed name is, so nothing is looked up or
guessed. `mortgage_lots` holds the result, with how each was read:

| Read as | Unplaced mortgages | Properties they could be on |
|---|---|---|
| lot: known subdivision, and a lot | 13,436 | 27,182 |
| unit: known condominium, and a unit | 2,275 | 20,068 |
| section: metes and bounds, by section, township and range | 861 | 33,487 |
| subdivision: known name, no lot or unit | 284 | 20,119 |
| like_name: a new name that starts like a known one, held to the lot | 271 | 12,054 |

Of 18,114 unplaced mortgages, 17,082 (94.3%) were read in full. Half of the hidden ones came down to
one property, but a tenth to 48 or more: a section or a whole subdivision is wide on purpose.

**No property is called `searched` because of this yet.** A lot is not counted toward the 95% line
(tied, or prints an address), which is the owner's. If a lot read in full did count, 98.4% of the
county's mortgages would be placed and **24,945 properties (26.2%)** would become `searched`.

**The real rate is probably about 98% to 99%, not 99.19%.** The hidden mortgages are ones the county
could give a number. Checked against the borrower's own deed (within 30 days, one property), the lot
reached the deed's property for 97.1% of hidden mortgages (5,866) and 95.4% of the unplaced ones
(7,557). And 5.7% of the unplaced ones are not read in full, against 1.9% of the hidden ones: for
those only the owner's name is left. The range is an estimate, not a count.

How the test was kept fair: the rule was written on one set of hidden mortgages. The 99.19% is
from another 10,000, none of them in the set the last version was chosen on.

**Hamilton OH can't be done this way.** Of 9,780 unplaced mortgages in the sample, 1,148 print a plat
and lot, and its parcel numbers don't hold the lot, so only a lot already seen on a tied record
helps: 331 (3.4%). Where that could be checked it was right for 1,892 of 2,081 (91%). Another 5,765
print only an old page reference (`85/12C`) that no tied mortgage prints, so nothing says what it means.

## What the test does not show

**The real catch rate in Philadelphia is probably lower than 99.80%.** The hidden mortgages are ones
the city could give a parcel number, so their addresses are good. To see how good the others are,
each was paired with a deed to the same people recorded within 30 days (one deed only):

- the address agrees with the deed's on 93.8% of mortgages that have a number (46,271 pairs),
- and on 88.8% of those that don't (56,183 pairs).

So about 5% to 11% of the mortgages that need this rule print a wrong or different address, and only
the owner's name can catch those (87.61%). That puts the real catch rate at about **98.4% to 99.1%**.
This is an estimate, not a count.

Other limits:

- Counting only today's owner, and not past ones, 468,991 Philadelphia properties (80.3%) would be
  `searched`. A past owner's mortgage is usually paid at the sale, but the record doesn't say so.
- A mortgage whose borrower's middle initial comes and goes is matched only by its address.
  Dropping initials caught 2 points more by name and cost 35,000 `searched` properties: not done.
- Only Philadelphia's source keeps the address of a document with no parcel (`data_issue`
  `no_parcel_id`, loaded into `untied_documents`). Another recorder that prints one can use the same
  shape: `{"document_id": ..., "rows": [{"street_address": ..., "unit_num": ...}]}`.
- Another county can use the lot rule only if its parcel numbers hold the lot. Which others do was
  not checked.
- The county-wide build took 21 seconds for Philadelphia. A full index build was not timed.
- The weekly match still answers by county only: its run does not keep the addresses
  (`matching/equity.py`, piece 20).
