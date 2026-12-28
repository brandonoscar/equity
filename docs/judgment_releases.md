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
- its wording does not say mortgage (`MORTG`, `MTG`, `DEED OF TRUST`);
- the judgment does not read `(satisfied)`.

Each such pair gets a tie level:

| tie | basis | meaning | closes? |
|---|---|---|---|
| 1 | creditor | the satisfaction's creditor is the judgment's creditor | yes |
| 2 | assignee | it is a recorded assignee of the judgment | yes |
| 4 | doubt | the names only share a distinctive word, or the satisfaction names no creditor | no |
| 6 | mortgage | a mortgage of that debtor by that same creditor could be what it pays, and the wording does not say judgment | no |

One satisfaction closes one judgment. The judgments and satisfactions that touch each other
form a group, which is matched as a whole:

- **paid_parties** ("paid, by matching parties"): every way of pairing up the group pays this
  judgment. `release_uid` is set only when the same satisfaction pays it in every pairing.
- **one_of_n**: the group pays some of its judgments, but the records can't say which. The
  rule never picks by date. With two judgments by one creditor and one satisfaction, both
  are left one of two.
- **unclear**: the only satisfaction could pay a mortgage instead.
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
- A judgment counts as right when it is called paid and its own satisfaction is in its
  group. It is scorable only when the truth says it was paid.
- Two runs: only the test's citations hidden, then every citation in the county hidden.

| | test citations hidden | every citation hidden |
|---|---:|---:|
| test satisfactions / judgments | 906 / 881 | 906 / 881 |
| judgments called paid | 878 | 905 |
| right / wrong | 658 / 1 | 660 / 3 |
| **precision where scorable** | **99.8%** | **99.5%** |
| unscorable calls | 219 | 242 |
| one_of_n / unclear | 225 / 3 | 306 / 17 |
| satisfaction named: right of named | 597 of 599 | 569 of 573 |

- **The 97% bar is met where the answer is known**, so the label is `paid_parties`.
- **Floor:** counting every unscorable call as wrong gives 658/878, which is 75%.
  - A hand sample of 6 unscorable calls all looked right: uncited satisfactions with the
    judgment's creditor and debtor, one reading "RELEASE OF ABSTRACT JUDGMENT".
  - The sample is small. Switching to `maybe_paid` is one constant if the owner wants the
    floor to rule.
- **The wrong call** checked by hand (test citations hidden) was a satisfaction that paid
  another judgment between the same two parties. The 2 extra wrong calls with every citation
  hidden weren't checked.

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
| of which could close (creditor or assignee) | not measured | 9,469 | 6,794 |
| of which could pay a mortgage instead | not measured | 574 | 13 |

Satisfaction wording:

- **Duval:** SATISFACTION 1,173,359; RELEASE 524,702; TERMINATION 123,654; SATISFACTION NO
  FEE 2,365.
- **Santa Rosa:** SATISFACTION 360,154; TERMINATION 46,849.
- **Brevard:** SATISFACTION 202,977; RELEASE 99,621; TERMINATION 65,522; DISCHARGE 900.

Judgments before and after the rule (before, every one reads open, since nothing is cited):

| | Santa Rosa | Brevard |
|---|---:|---:|
| paid, by matching parties | 5,071 | 3,365 |
| one of N paid | 12,025 | 7,415 |
| unclear (could pay a mortgage) | 456 | 21 |
| open, no satisfaction fits | 102,260 | 63,904 |

- **Duval** needs its party tables (3.9 GB). That is past the 5 GB download limit for this
  piece, so only its wording is counted.
- **Brevard's one_of_n groups** are mostly two or three judgments by one debt buyer against
  one debtor with a single satisfaction.
  - A masked sample of 8 two-judgment groups were all like this.
  - Florida records don't say which judgment the satisfaction pays, so they stay one of N.
- **Not scored in Florida.** Florida has no citations to hide, so precision there isn't
  measured. The Texas figure is the only test.

## Known limits

- A satisfaction filed against a debtor name the judgment spells differently is missed
  (open, not wrong).
- A creditor renamed by merger, with no recorded assignment, gives doubt (never closes).
- PR 336's test case `judgment-paid-uncited` can't pass honestly:
  - its satisfaction (J2-SAT) names only the creditor, and an open control judgment (J1) has
    the same creditor and date;
  - any rule that called J2 paid would have to guess;
  - its scorer also reads `instrument_refs` directly;
  - adding J2's debtor to J2-SAT in that branch would make it pass with this rule.
