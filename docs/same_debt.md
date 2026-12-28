# Counting each debt once

`equity.matching.same_debt` groups the recorded papers of one debt, so equity and lien order
count one amount. Every paper stays listed, with the reason it was joined. The rules are in the
module's docstring.

| Reason | What ties the papers |
|---|---|
| `corrects`, `re_records`, `extends` | the later paper cites the earlier one |
| `same_case` | both carry one court case, and the case holds one judgment |
| `court_and_recorded` | a court's judgment and its recorded paper: one of each, alike in amount, debtor and creditor |
| `correction_type` | the paper's type says it is a correction, and exactly one earlier paper on the lot fits |
| `same_paper` | same signing date, amount, borrowers, lots and lender, recorded on different days |
| `modifies`, `assignment`, `earlier_agreement`, `amounts_add_up` | a consolidation or modification covers the loan: its stated amount is counted instead of the loans it joins |

What is never done:

- Two papers alike in every way and recorded on one day stay two debts. So do two judgments of
  one amount, debtor and creditor that nothing ties. Each names the other in `maybe_same`.
- An agreement's amount is not used when it covers loans outside the data in ways that make the
  amount doubtful. The `note` says why: `agreement_states_more`, `agreement_states_far_less`,
  `agreement_states_no_amount`, `two_agreements_same_day`, `part_released`.

A release of one recording closes the whole debt, unless another recording of it came on or
after the release's day.

## Measured on New York City

ACRIS (`ny.nyc.acris.real`), mortgages recorded from August 2015, without the few
lots that carry 200 papers or more: 675,578 mortgages and 224,438 agreements make 662,609 debts. The papers' own amounts were read from the index, not from
the scanned papers.

100 groups drawn from a quarter of the lots and read by hand (28 corrections, 12 corrections that
are also the same paper, 8 cited corrections, 22 same papers, 30 agreements): none looked wrong. An
earlier draw found one doubtful join, a correction for a sum far from the loan's. The rule now
asks for an agreement that states that sum, and the 100 were drawn again after the change. The
two draws share many groups, so this is not a fully fresh sample.

## Judgments

Erie County NY's clerk index names 382 extensions that cite an earlier paper. Most cite a
mechanics lien. 78 are judgment renewals, and only one of the judgments they cite is in the index,
which starts in December 2016. So renewals are checked with planted cases only.

Of 45 pairs of Erie judgments with one unusual amount on different days, 7 share debtor and
creditor, and nothing in the index says whether they are one debt. They are counted twice and
named to each other.

## Where it shows

| Output | Field |
|---|---|
| lien stack, each document | `debt`: the debt it belongs to, `same_as` with the reason, the amount counted, `note`, `maybe_same` |
| lien stack | `agreements` (the consolidations and modifications on the lot), `mortgage_debts` (`principal_known` once per debt, `principal_papers` as recorded) |
| lien stack, position | `senior_debts`, `senior_papers_amount`, `own_debt_papers`; rank and amount ahead count each debt once |
| match, `mortgage_status` | `debt_uid`, `debt_open`, `debt_amount`, `debt_papers_amount`, `debt_same_as`, `debt_agreement`, `debt_note`, `debt_maybe_same`; `status` is unchanged |
| match, `debtor_summary` | `open_mortgages` still counts papers; `open_mortgage_debts` counts debts; `open_mortgage_amount` and `equity_est` count each debt once |
| liens ahead of a claim | `debts_ahead`, `papers_amount_ahead`; each lien says `counted` and `same_debt_as` |
