# What our match tests are missing

Measured 2027-01-01 on copies of stored records already on this machine: no downloads from storage, counts only, no names.
The copies hold part of some sources, so every count is a floor for that source, not a total. Pennsylvania was left out
because another session is measuring match levels there.

## How the matcher works today

- It compares a debtor with a property owner on name + address, name + ZIP, or company name + place (`src/equity/matching/resolve.py`).
  Every person rule needs an address, a ZIP or a town on the debt. The one exception is a debt that prints its parcel number.
- So a debt that prints only names can't reach a person's property by name at all. In the 60 debt lists tested, 59 print no address.
- "Evidence adds up" counts three kinds of support: place, a former address, and a company whose tax bill goes to the debtor's home
  (`EVIDENCE_KIND`). A second person on the debt is not one of them.
- A separate tool (`equity.federal_keys`, docs/federal_keys.md) already has a two-name rule. It reads joint bankruptcies in 10
  counties and the judgments of one county, Westchester. The matcher does not use it. A saved search,
  `two_debtors_co_own_parcel`, shows the same kind of pair as a lead.

## Test 1: two debtors who own one parcel together

Rule: both full names agree with two owners of one parcel. Word order is ignored, middle initials may not conflict.
Check: give each debtor a partner taken from another debt in the same county, with the same shared surname where the real pair
shares one, then count how often that made-up pair owns a parcel together.

| | Count |
|---|---:|
| Debt lists tested (county recorder indexes and judgment files, 12 states) | 60 |
| Debts naming at least one person | 702,781 |
| Debts naming 2 to 6 people | 97,247 |
| **Debts where two of them own one parcel together** | **15,190** |
| Of those, in lists that print no address, so the matcher can't reach them by name | 15,093 |
| Different couples | 8,267 |
| Couples whose shared parcels carry two or more mailing addresses (could be two couples with the same names) | 380 (4.6%) |
| Made-up pairs that hit by chance | 11 of 73,874, which puts chance hits at about 0.14% of the real ones |

By state (debts found): WV 5,985 in 24 counties, GA 5,157 in two counties' lists, NY 2,148, TX 991, OK 335, MT 138, OH 108, UT 98, DE 78,
WA 68, CO 45, FL 39, SC 0.

Where the debt does print an address (Westchester), 64 of the 92 pairs found also agree on address (70%). The other 28 may have
moved, or own a second property, or be wrong: can't tell. Chance there is about 2%, the same as docs/federal_keys.md found.

What kinds of debts these are, in five lists read more closely:

| List | Mostly | Already released |
|---|---|---|
| Newton GA | 1,055 executions, 528 statutory liens | 65% |
| Dougherty GA | 3,407 executions | 77% |
| Erie NY | 1,421 state tax liens, 280 federal tax liens, 166 judgments | 64% |
| Lubbock TX | 578 mechanics liens | 3% |
| Wood WV | 506 state tax liens | no release links in this copy: can't tell |

So this rule mostly finds tax liens, executions and contractor liens on couples. It finds few large commercial judgments.

## Test 2: two debtors together on a deed or mortgage, and one of them owns now

Florida's roll prints one owner per parcel, so Test 1 finds almost nothing there. The recorder index has the second name.

| County | Debts with 2+ people | Together on a deed or mortgage | And one is on today's roll | Made-up pairs that hit |
|---|---:|---:|---:|---:|
| Volusia FL | 4,008 | 727 | 613 | 0 of 3,024 |
| Osceola FL | 3,064 | 65 | 39 | 0 of 1,953 |
| Wakulla FL | 1,167 | 154 | 119 | 0 of 974 |
| Gadsden FL | 1,510 | 156 | 113 | 2 of 1,260 |
| Citrus FL | 617 | 68 | 59 | 0 of 282 |
| Dougherty GA | 8,362 | 1,277 | 966 | 11 of 5,833 |
| Newton GA | 7,436 | 1,905 | 1,648 | 3 of 4,845 |
| Canadian OK | 1,542 | 72 | 56 | 0 of 673 |
| Missoula MT | 1,925 | 129 | 102 | 0 of 968 |

Across the nine: 4,553 debts, 3,715 with one of the two on today's roll. 16 made-up pairs of 19,812 hit (0.08%), against about 10% of real debts.
The step from "these two are a couple" to "this one is the owner on the roll" still rests on one name, so the parcel should come from
the deed or mortgage itself where it prints one.

## Test 3: your boat example (the second name turns up in another record, at the property)

Westchester, with the judgment's own addresses hidden. Debtor A has the same name as an owner. Debtor B is seen in a different case at
that owner's address.

| | Count |
|---|---:|
| Judgments found | 154 |
| Where the hidden address then agreed | 125 (81%) |
| Where B is not an owner on the roll, so only the other record shows the tie | 120, of which 93 agreed (78%) |
| Share expected by chance, from made-up partners | about 12% |

The idea works. It is strong enough for a person to review, not to accept on its own. Other court cases stood in for the boat list here.
How many it finds depends on how many people the second list covers.

### The same test with a real outside list

Texas publishes 425,462 farm and timber tax exemptions with names and mailing addresses (downloaded 2027-01-01, deleted after the test).
Same rule: one debtor has the owner's name, the other is listed at that owner's address.

| County | Debts with 2+ people | Tied by the farm list | Swapped partner |
|---|---:|---:|---:|
| Lubbock TX | 1,366 | 10 | 0 |
| McLennan TX | 1,253 | 35 | 0 |
| Williamson TX | 277 | 6 | 0 |
| Taylor TX | 251 | 0 | 0 |

Clean, but small: 51 debts. Some are already found by Test 1. A list helps only as far as it covers people, so a voter file (most adults) should
beat a boat, farm or licence list (a few percent of adults). The farm list's second address field is almost always unusable: one row in
425,462 had two different street addresses.

## Test 4: a company and a person on one debt, and the state's company list

Many judgments name both a company and a person: 5,660 of 39,706 company judgments in Westchester, 6,163 of 11,854 in Erie,
4,311 of 6,080 in Hamilton IN, 1,365 of 1,623 in Volusia FL. That alone proves no tie between them. Volusia and Duval list every
defendant as a debtor, and the company there is often a garnished employer or a lienholder (`config/match_sources/judgment_indexes.yaml`).
So the pair counts only when another record ties the person to the company.

Erie NY, where no debt prints an address, against New York's public list of active companies (a source we already hold):

| | Count |
|---|---:|
| Debts naming a company and a person | 8,951 |
| Company is on the state list today | 1,860 |
| The person is its listed chairman or contact | 443 (0 with a swapped person) |
| **The person owns the parcel at an address the list gives for the company** | **158 debts, 109 pairs (0 with a swapped person)** |

It also shows who to look at behind a company debtor: for 1,241 company debts the listed chairman or contact owns the parcel at the
company's listed address. That never means the person owes the debt.

Without the state list, tying a company's tax-bill address to its co-debtor's property finds very little: 31 debts in 12 counties.

## Test 5: how far one name alone can go

Westchester, where the debt's address can be used as the check. "Agrees" means the owner has the debtor's street address, or at least its ZIP.
A miss may still be the right person who moved.

| The name is held by | Middle initial | Cases | Same street address | Same street or ZIP |
|---|---|---:|---:|---:|
| one owner address in the county | both print it and agree | 722 | 64% | 81% |
| one owner address | neither prints one | 4,239 | 44% | 59% |
| one owner address | one side prints one | 3,130 | 38% | 51% |
| 2 to 3 addresses | both agree | 192 | 47% | 67% |
| 4 or more addresses | one side prints one | 924 | 14% | 33% |

A random address shares the ZIP 1.7% of the time. So how rare the name is in the county, and the middle initial, both carry real
information that no rule uses today. It is enough to sort a review list, not to accept a match.

## Test 6: what a voter file adds to the owner roll

Surry County NC: the state's free voter file for the county (49,074 registered voters, downloaded 2027-01-01, deleted after the test) against the
stored owner roll (38,959 different person names on the roll). The address is the check.

| | Count |
|---|---:|
| Voters whose name is on the owner roll | 23,064 |
| **Voters not on the roll who live at, or get mail at, an owner's address** | **14,207** (29% of all voters) |
| Of those, sharing a surname with that owner | 8,054 |

For voters whose name is on the roll, how often are they really that owner?

| Registered voters in the county with that first and last name | Middle name | Voters | Same street address | Same street or ZIP |
|---|---|---:|---:|---:|
| one | agrees | 14,793 | 88% | 97% |
| one | nothing to compare | 3,308 | 85% | 94% |
| 2 to 3 | agrees | 3,348 | 83% | 94% |
| 2 to 3 | nothing to compare | 766 | 50% | 70% |
| 4 or more | nothing to compare | 196 | 24% | 52% |

What this means: the voter file counts how many adults in the county share a name, which the owner roll can't do (renters aren't on it).
It also names the adults who live with an owner but aren't on the deed, which is the missing half of Tests 1 and 3.
Limits: one rural county. These are residents, and a debtor may have left the county or never registered, so these rates are not match rates
for debtors. North Carolina's deed indexes hold no judgments, so the file could not be tried on debts here.

## Tried and not worth building

Same lender: is the company that won the judgment also the lender on the debtor's mortgage? 121 debts in nine FL and GA lists, against 47 by
chance. Too few and too often wrong.

## Records we hold that the matcher does not use this way

- **Company lists and licence boards (175 sources).** Read only to name the people behind a company. A person found there at a home address is never
  used as another address for that name. "Former address" is built only from deeds, mortgages, permits and owner rolls.
- **Lists the matcher never reads:** unclaimed-property owners (OH, OK, NJ, MO, RI, TX, CA), rental registrations and landlords
  (Cleveland, Minneapolis, Detroit, Seattle, Syracuse, New York City), building-permit owners, short-term rentals, excess-proceeds owners,
  tax preparers, CMS facility owners, eviction filings. 1,120 of 3,916 stored sources are read by no match run.
  213 of those are recorder indexes, and 195 of the 213 are left out for a reason already written down: 65 loads
  aren't finished, 32 showed no debts in a sample, 30 are loaded but not sampled yet, 23 have no owner list any run reads.
- **An address list helps only when the debt prints an address or a second name.** With one name and no address, more lists bring more
  namesakes. The second name, the company or the middle initial is what picks the right person.
