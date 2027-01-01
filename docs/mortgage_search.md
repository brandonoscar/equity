# Could a mortgage we can't place be on this property?

Equity is a value less the mortgages on the property. Some recorded mortgages name no parcel, so
"no mortgage found" can be wrong. `equity.mortgage_search` answers two questions, and only the
first decides whether equity is claimed.

1. **The county** (`v_mortgage_search`): are at least 95% of its mortgages tied to a parcel? Only
   then does `equity_est` get a figure. This line is the owner's and is unchanged.
   A parcel number the county's roll doesn't use ties nothing. Where under half the parcel numbers
   on a recorder's mortgages are on the roll (`unjoined_recorders`), that recorder counts as not
   searched in that county. Equity is then unknown in the equity table, lien stack, leads, ranked
   and court judgments and the weekly match, as the claim package already said. Dauphin PA is one:
   none of its 82,057 recorded lots are on the roll, and it used to read `searched`. Under half,
   and not 95%, because lots split or merged since are off the roll in every county. So a county
   with 50% to 95% of them on the roll still reads `searched`, and a mortgage under a number that
   is not on the roll is missed there. A roll of one city is judged by its own parcels: the
   recorder's numbers match if at least 10% of them are found.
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
  hold the lot (`config/parcel_lots.yaml`; Indian River FL, and five more once their deeds are tied). See "By lot" below.

Any one is enough. Exact rules, no guess and no score.

`searched` also needs 95% of the county's mortgages to be tied to a parcel or to print an address,
because a name alone misses too many (below).

## What was measured (2026-12-28)

**The test.** Take mortgages that have a parcel number, hide the number, and see whether the rule
still lists each one for its own property. A miss is the error that matters.

| County | Hidden | Caught | By address | By owner's name |
|---|---|---|---|---|
| Philadelphia (every stored file) | 42,283 | **99.80%** | 98.64% | 87.61% |
| Indian River FL (every stored file) | 10,000 | **99.10%** (96.62% by lot) | none printed | 86.44% |
| Hamilton OH (795 of 20,834 files) | 10,000 | 40.81% | none printed | 40.81% |

Hamilton's share is low partly because the sample holds few of the earlier deeds that name past
owners.

**The answers.**

| County | Properties | `searched` | `possible_mortgage` | `unknown` | Tied or print an address | Anywhere |
|---|---|---|---|---|---|---|
| Philadelphia | 583,739 | **271,947 (46.6%)** | 311,297 | 495 | 99.89% | 96 |
| Indian River FL | 95,209 | 0 | 66,630 | 28,579 | 72.5% | 27 |
| Hamilton OH (sample) | 419,445 | 0 | 38,512 | 380,933 | 33.7% | 538 |

Of Philadelphia's 271,947, there are 125,786 with no mortgage on record at all. **Those show an equity
figure, as an estimate** (owner's ruling, 2026-12-28): `equity_checked_est` is the property's value,
and `equity_label` beside it always says `ESTIMATE: no mortgage found; a missed one would make this
too high`. It is kept apart from `equity_est`, which stays empty there, and is never added into the
known total of a claim package. The other 146,161 have a mortgage tied to them, and Philadelphia
prints no loan amount, so their equity stays unknown.

## By lot (`equity.legal_lots`)

Indian River prints no address on a mortgage, but 98.9% of the unplaced ones print a legal
description, and the county's parcel numbers hold the section, subdivision, block and lot. The
county's own tied records say which subdivision a printed name is, so nothing is looked up or
guessed. `mortgage_lots` holds the result, with how each was read:

| Read as | Unplaced mortgages | Properties they could be on |
|---|---|---|
| lot: known subdivision, and a lot | 13,390 | 28,388 |
| unit: known condominium, and a unit | 2,468 | 14,590 |
| section: metes and bounds, by section, township and range | 820 | 30,659 |
| subdivision: known name, no lot or unit | 134 | 7,472 |
| like_name: a new name that starts like a known one, held to the lot | 341 | 13,092 |

Of 18,114 unplaced mortgages, 16,531 (91.3%) were read in full. Not read in full: any part that is
like_name (right too seldom, see below), that fits more than 2,000 properties, or that says there is
more (`ETC`, "see instrument"). Half of the hidden ones came down to one property, but a tenth to 49
or more: a section or a whole subdivision is wide on purpose.

**No property is called `searched` because of this yet.** A lot is not counted toward the 95% line
(tied, or prints an address), which is the owner's. If a lot read in full did count, 97.6% of the
county's mortgages would be placed and **28,579 properties (30.0%)** would become `searched`.

**The real rate is probably about 98% to 99%.** The hidden mortgages are ones the county could give a
number. Checked against the borrower's own deed (within 30 days, one property), the lot reached the
deed's property for 96.8% of hidden mortgages (5,866) and 95.2% of the unplaced ones (7,557). And
8.7% of the unplaced ones are not read in full, against 4.6% of the hidden ones: for those the
owner's name does more of the work. The range is an estimate, not a count.

A second sample of 10,000 gave 99.12%. Neither shares a mortgage with the last set the first version
was tuned on; earlier tuning sets were not kept, so some overlap with those is possible.

### Five more Florida counties

Their parcel numbers hold the lot too, but only Okeechobee's recorder prints parcel numbers. For the
other four the names were learned from deeds, tied by the book and page the state's tax roll gives
for each property's last sale. **No mortgage is tied to a property in those four**, so the index has
no answer for them until `equity.deed_links` ties their deeds and a mortgage; the layouts are
in `config/parcel_lots.yaml`, ready for that. Okeechobee's works now: 6,451 of its
11,420 mortgages (56.5%) are already tied. Its shares of all mortgages below include those.

Two tests, by lot alone (no owner names): deeds with a known parcel, hidden; and real mortgages whose
borrower is the buyer on a deed recorded the same day, which should reach that deed's property.

| County | Hidden documents caught | Same-day mortgages caught | When read in full | Mortgages read in full |
|---|---|---|---|---|
| Hernando | 86.9% of 2,646 | **91.5%** of 2,750 | 98.7% | 86.4% |
| Citrus | 90.7% of 3,000 | **93.4%** of 651 | 97.2% | 85.0% |
| Walton | 82.9% of 2,361 | **89.9%** of 583 | 96.5% | 68.7% |
| Highlands | 82.8% of 2,228 | **85.7%** of 307 | 96.7% | 81.1% |
| Okeechobee | 78.0% of 3,000 | **76.6%** of 672 | 93.3% | 82.2% |

(The last two columns are for same-day mortgages and for a sample of all mortgages.) The test has a
ceiling below 100%: in Indian River only 96.0% of tied mortgages are on the same property as the
buyer's nearby deed.

**How often the lot leaves exactly one property**, and how often it is the right one:

| County | One property | Right, in the same-day test |
|---|---|---|
| Hernando | 63.9% of mortgages | 99.3% of 1,810 |
| Highlands | 47.8% | 98.1% of 154 |
| Okeechobee | 26.2% | 90.3% of 155 |
| Citrus | 14.0% | 98.8% of 85 |
| Walton | 8.8% | 90.4% of 73 |

The last three samples are small: another sample of days gave Walton 98.8% of 81. Only Hernando's are
tied to a property by this (next section).

What still goes wrong: a subdivision with no recent sale has no name to learn (these counties teach
from the last sale only); a new name that starts like an old one is right about half the time; and
Walton often prints `ETC` for the rest of the property.

### Hernando: tied by lot

`equity.lot_links` ties a Hernando mortgage whose lot leaves exactly one property (owner's ask,
2026-12-28). It ties **12,663 of 19,954 mortgages (63.5%)** to 10,740 properties, always labeled
`linked by rule`. It is stricter than the list above: at most four lots, and the property's own
number must hold the printed lot and block. **The links are not in the shared lake.** They were made
on a local copy; loading them is the owner's decision.

| Check | Mortgages | Result |
|---|---|---|
| The borrower's own deed, same day, is tied to one property (half kept back from tuning) | 1,686 | **99.5%** right (1,678) |
| Purchases beside a deed tied by the roll: borrower or seller is the roll's owner | 3,506 | 99.5% |
| Purchases beside a deed the roll doesn't print | 3,162 | 96.4% |
| No deed of the borrower's near that day, mostly refinances | 5,995 | 97.1% |
| All tied | 12,663 | 97.6% |

The last four compare names, for every tied mortgage: a word of the borrower's name is in the
owner's name on the tax roll, or the owner is on the other side of one of the borrower's deeds. A
random property passes 0.9% of the time. They are a floor, not an error rate: a property held in a
trust or another family member's name fails although the tie is right. So refinances have no direct
test; at least 97% are right.

- **A paid-off mortgage still looks open.** Payoffs are not tied by this, and Hernando's index prints
  no loan amount.
- The deeds that teach the names are tied first: 14,808 deed and property pairs, and the buyer
  shares a name word with the roll's owner on 94.6% (random pairs: 1.0%).
- The county stays `partly_searched`, so no `equity_est` appears. In an index built from these links
  alone, 10,740 properties show a mortgage, and none reads `searched`.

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
- Another county can use the lot rule only if its parcel numbers hold the lot. Brevard's and Duval's
  don't look like it by their shape; Putnam's and Santa Rosa's do, and were not measured.
- The county-wide build took 21 seconds for Philadelphia. A full index build was not timed.
- The weekly match still answers by county only: its run does not keep the addresses
  (`matching/equity.py`, piece 20).
