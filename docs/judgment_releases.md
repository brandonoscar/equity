# Judgments paid by satisfactions that cite nothing

`equity.matching.judgment_releases` ties a recorded satisfaction or release that cites no
document to the judgment it pays, from the parties alone. It applies the same rule as
`equity.matching.release_links`, which does this for mortgages (PR 331), and reuses that
module's matching code.

## The rule

A satisfaction can pay a judgment when all of these hold:

- it is in the same county index (the same source);
- it names one of the judgment's debtors (debtor, borrower, defendant or grantor), by name key;
- it was recorded on or after the judgment;
- it cites nothing, and nothing cites the judgment;
- its wording does not say it pays something else: mortgage, deed of trust, tax lien (`FTL`,
  `STL`), mechanic's lien, lis pendens, tax certificate (delinquency), or a termination
  (`OTHER_WORDING`);
- the judgment does not read `(satisfied)`.

Each such pair gets a tie level:

| tie | basis | meaning | closes? |
|---|---|---|---|
| 1 | creditor | the satisfaction's creditor is the judgment's creditor | yes |
| 2 | assignee | it is a recorded assignee of the judgment | yes |
| 4 | doubt | the names only share a distinctive word, or the satisfaction names no creditor | no |
| 6 | other_lien | something else of that debtor and that same creditor could be what it pays, and the wording does not say judgment (below) | no |

"Something else" (tie 6) is, recorded on or before the satisfaction:

- another lien or obligation at any date (`OTHER_LIENS`): mortgage, deed of trust, federal or
  state tax lien, mechanic's, HOA or statutory lien, modification, financing statement,
  contract for deed;
- a paper the index doesn't describe (doc type OTHER, such as Santa Rosa's COURT PAPER) dated
  after the earliest judgment the satisfaction could pay. Earlier papers of the lawsuit are
  not what a satisfaction pays;
- such a paper worded as a judgment at any date (Brevard's JUDGMENT REAL PROPERTY).

One satisfaction closes one judgment. The judgments and satisfactions that touch each other
form a group, which is matched as a whole:

- **paid_parties** ("paid, by matching parties"): every way of pairing up the group pays this
  judgment. `release_uid` is set only when the same satisfaction pays it in every pairing.
- **one_of_n**: the group pays some of its judgments, but the records can't say which. The
  rule never picks by date. With two judgments by one creditor and one satisfaction, both
  are left one of two.
- **unclear**: the only satisfaction could pay something else instead (tie 6).
- **maybe_paid**: the label used instead of paid_parties if the test below falls under 97%.
  It is one constant, `PAID_STATUS`.

Nothing is dropped. A judgment called paid stays in the leads, the debtor summary and
`open_amount`; the new columns label it.

## Where it shows

- **Weekly match** (`matching/equity.py`): `judgment_status` gives each debtor's judgment its
  status. `debtor_summary` gains `judgments_paid_parties`, `judgments_paid_unclear` (one_of_n
  plus unclear) and `judgment_release_links`. Inputs are the debt sources' own records.
- **Lien stack** (`forensic.priority_stack`, and so the title report): each recorded judgment
  that isn't released gets `judgment_release_link` (null when no satisfaction could pay it),
  with a `label`. A paid one reads `release_status: released_by_parties`. A satisfaction
  carries no parcel, so the stack finds it by the debtor's name key in the judgment's own
  source. With `as_of`, only records on or before the date count.
- **Claim package**: piece 22 owns `claim_package.py`. The line it needs is in the PR text.

## Hidden-citation test: Lubbock and Tom Green TX

Command: `python -m equity.matching.judgment_releases <lake> <sources...>`.

- The truth set is the satisfactions that cite exactly one judgment and nothing else.
- Their citations are hidden and the rule is run on the rest.
- A judgment called paid is right when the truth says it was paid. It is wrong when every
  satisfaction that could pay it is a test satisfaction that paid another judgment. Otherwise
  it can't be scored.
- Two runs: only the test's citations hidden, then every citation in the county hidden.

| | test citations hidden | every citation hidden |
|---|---:|---:|
| test satisfactions / judgments | 906 / 881 | 906 / 881 |
| judgments called paid | 871 | 894 |
| right / wrong | 653 / 1 | 651 / 2 |
| **precision where scorable** | **99.8%** | **99.7%** |
| unscorable calls | 217 | 241 |
| one_of_n / unclear | 211 / 9 | 275 / 39 |
| satisfaction named: right of named | 594 of 596 | 570 of 572 |

- **The 97% bar is met where the answer is known**, so the label is `paid_parties`.
- **Floor:** counting every unscorable call as wrong gives 653/871, which is 75%.
- **The wrong call** checked by hand (test citations hidden) was a satisfaction that paid
  another judgment between the same two parties.

## Second hidden-citation test: Okeechobee FL

Okeechobee is the one Florida clerk index on hand whose satisfactions cite what they release
(13,876 citations), so the same test runs there.

| | test citations hidden | every citation hidden |
|---|---:|---:|
| test satisfactions / judgments | 202 / 198 | 202 / 198 |
| judgments called paid | 235 | 261 |
| right / wrong | 108 / 2 | 106 / 2 |
| **precision where scorable** | **98.2%** | **98.1%** |
| one_of_n / unclear | 326 / 11 | 501 / 28 |
| satisfaction named: right of named | 97 of 97 | 95 of 95 |

- **Hand check of the 127 unscorable calls:**
  - all generic SATISFACTION or RELEASE;
  - none could pay another lien or paper of the same parties;
  - 18 share their parties with another judgment: 15 of those were in the same group and
    also called paid, and the other 4 judgments were already paid by a citing satisfaction.
- So both tests pass the 97% bar: Texas 99.8%, Okeechobee 98.2%.

## Hand check of the calls the test can't score

Every one of the 218 Texas judgments called paid but not in the truth set (217 unscorable plus
the 1 wrong) was read against the county's stored records: the satisfaction's wording,
citations anywhere in the county, and every other document, of any type, between the same
debtor and creditor recorded before the satisfaction.

| finding | judgments |
|---|---:|
| contradicted by the records | 0 |
| a release elsewhere cites the judgment | 1 |
| wording says judgment ("RELEASE OF ABSTRACT JUDGMENT", "RELEASE AJ STATE") | 64 |
| generic "RELEASE", and nothing else of those parties it could pay | 153 |

- **The first pass found 2 defects, now fixed:**
  - Tax-lien releases (RELEASE FTL, RELEASE STATE TAX LIEN) were tied to judgments of the same
    parties: 3 wrong calls.
  - A satisfaction whose own names weren't indexed lost its citation, so the judgment it cites
    looked uncited.
- **What the generic ones rest on:** no stored record contradicts them, but none proves them
  either. The index holds no text beyond the type (legal descriptions read "SEE INSTRUMENT").
- **Measured rate:** 653 right, 1 wrong, 64 supported by wording, 153 consistent and unproven.
  So between 75% (unproven counted wrong) and 99.8% (scored only). No call is known wrong
  beyond the 1 the test found.

## Florida: payoffs that cite nothing

None of the three Florida clerk indexes stores any citation (no `instrument_ref`), so every
satisfaction cites nothing. Satisfaction wording never says judgment or mortgage, so only
the parties can tell.

| | Duval | Santa Rosa | Brevard |
|---|---:|---:|---:|
| instruments | 10,516,072 | 2,199,622 | 2,161,765 |
| satisfactions and releases (all uncited) | 1,824,080 | 407,066 | 369,020 |
| judgments | 1,853,256 | 119,812 | 74,705 |
| satisfactions naming a judgment debtor | not measured | 54,393 | 17,875 |
| satisfactions in a judgment pair | not measured | 12,038 | 7,002 |
| of which could close (creditor or assignee) | not measured | 8,174 | 6,724 |
| of which could pay something else instead | not measured | 2,041 | 150 |

Satisfaction wording:

- **Duval:** SATISFACTION 1,173,359; RELEASE 524,702; TERMINATION 123,654; SATISFACTION NO
  FEE 2,365.
- **Santa Rosa:** SATISFACTION 360,154; TERMINATION 46,849.
- **Brevard:** SATISFACTION 202,977; RELEASE 99,621; TERMINATION 65,522; DISCHARGE 900.

Judgments before and after the rule (before, every one reads open, since nothing is cited):

| | Santa Rosa | Brevard |
|---|---:|---:|
| paid, by matching parties | 4,436 | 3,329 |
| one of N paid | 10,485 | 7,370 |
| unclear (could pay something else) | 2,631 | 102 |
| open, no satisfaction fits | 102,260 | 63,904 |

Hand check of the Florida paid calls:

- **Every paid call** was checked against every other document between the same debtor and
  creditor recorded before its satisfaction.
  - Brevard: none left.
  - Santa Rosa: 512 of 4,436 have a COURT PAPER of the same parties dated before the
    judgment, most likely papers of the same lawsuit. The rule doesn't treat those as
    something a satisfaction pays. The index can't confirm it.
- **A random 100** (50 per county) were read for spelling, gap and creditor:
  - debtor names identical on judgment and satisfaction: 99;
  - creditor names identical: 98, with one trustee suffix and one "III" suffix (a related
    company, uncertain);
  - every satisfaction came 10 or more days after its judgment (median about 450 days);
  - 8 Santa Rosa creditors are government bodies.
- **Not scored in Florida.** Florida has no citations to hide, so precision there isn't
  measured. Texas is the only score.
- **Texas: a random 100** paid calls read the same way:
  - debtor names identical: 90;
  - creditor names identical: 84. The rest are spelling variants of the same business ("&"
    vs "AND", "BANK OF" vs "BANK", a missing "NA" or "LP") or add a second co-creditor;
  - 23 satisfactions are worded as judgment releases;
  - gaps from 1 day to years, median about 430 days;
  - 9 creditors are government bodies.
- **Duval** needs its party tables (3.9 GB). That is past the 5 GB download limit for this
  piece, so only its wording is counted.
- **Brevard's one_of_n groups** are mostly two or three judgments by one debt buyer against
  one debtor with a single satisfaction. A masked sample of 8 were all like this. They stay
  one of N.

## Five more Florida counties

The same rule on the five smallest Florida clerk indexes in storage (small enough for the
download limit):

| | Martin | Gadsden | Okaloosa | Wakulla | Okeechobee |
|---|---:|---:|---:|---:|---:|
| satisfactions and releases | 291 | 9,977 | 17,573 | 13,965 | 13,894 |
| judgments | 76 | 7,188 | 6,635 | 4,463 | 6,733 |
| satisfactions in a judgment pair | 0 | 473 | 127 | 498 | 226 |
| paid, by matching parties | 0 | 249 | 87 | 210 | 125 |
| one of N paid | 0 | 422 | 74 | 567 | 152 |
| unclear | 0 | 5 | 0 | 16 | 6 |

- Okeechobee's figures here use every citation; its paid calls are on judgments no
  satisfaction cites.
- Martin's index is partial (1.3 MB stored), so it has no pairs.
- Gadsden's wording names the paper ("SATISFACTION OF MORTGAGE", "SATISFACTION OF
  JUDGMENT"), so its mortgage payoffs are excluded by wording.
- Okaloosa's wording includes "RELEASE LIS PENDENS" and "CERTIFICATE OF DELINQUENCY RELEASE".
  These now count as paying something else. No judgment's status changed.
- Still not run, because their data would pass the download limit: Highlands, Osceola,
  Walton, Indian River, Citrus, Volusia and Duval.

## Known limits

- A satisfaction filed against a debtor name the judgment spells differently is missed
  (open, not wrong).
- A paper indexed as OTHER is judged only by its date and wording; what it is isn't in the
  index.
- A creditor renamed by merger, with no recorded assignment, gives doubt (never closes).
- PR 336's test case `judgment-paid-uncited` can't pass honestly:
  - its satisfaction (J2-SAT) names only the creditor, and an open control judgment (J1) has
    the same creditor and date;
  - any rule that called J2 paid would have to guess;
  - its scorer also reads `instrument_refs` directly;
  - adding J2's debtor to J2-SAT in that branch would make it pass with this rule.
