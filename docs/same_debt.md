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
| `recorded_again` | a county with no signing dates: same amount, borrowers and lots, a shared lender, both open, recorded close together (below) |
| `modifies`, `assignment`, `earlier_agreement`, `amounts_add_up` | a consolidation or modification covers the loan: its stated amount is counted instead of the loans it joins |

What is never done:

- Two papers alike in every way and recorded on one day stay two debts. So do two judgments of
  one amount, debtor and creditor that nothing ties. Each names the other in `maybe_same`.
- An agreement's amount is not used when it covers loans outside the data in ways that make the
  amount doubtful. The `note` says why: `agreement_states_more`, `agreement_states_far_less`,
  `agreement_states_no_amount`, `two_agreements_same_day`, `part_released`.
- An agreement that states more than every open loan on the lot covers a loan the record does not
  hold. Its own amount is counted (`agreement_covers_unheld_loan`), and the other loans stay
  counted beside it. When one of those is itself under an agreement, the total may have been rolled
  over, and the loans count as recorded.
- An agreement that names only the new money of a refinance still leaves the older loan counted at
  its first amount, not the paid-down one. In the hand trace this overstated debt by 3 to 7%.
  Joining that older loan would be right about 98.7% of the time on New York's figures; when wrong,
  it would hide a whole loan, so it is not done.

A release of one recording closes the whole debt, unless another recording of it came on or
after the release's day.

## A county that prints no signing date

Dauphin County, PA prints no signing date and no reference to another paper, so nothing on a second
recording says it is one. For the sources under `recorded_again` in `config/payoff_links.yaml`, two
open mortgages with the same amount, borrowers and lots and a shared lender are one loan when
recorded on different days, counted from the first paper:

- up to 30 days apart, for any amount;
- up to 365 days apart, when the amount is not a whole thousand. People do borrow 50,000 from one
  bank twice in a year; 123,450 twice is one loan.

MERS stands in for many lenders. When each paper also names its own lender, those must match. 73 of
Dauphin's 212 pairs name MERS alone, so their lender is not known to be the same.

Not joined: borrowers printed JR and SR, a set with two papers of one day, a paper some payoff
already closed, and a borrower with more than 6 different amounts on the lot. The last is a timeshare company: hundreds of loans on one
lot at a few fixed prices, which made 90 false pairs before the limit. Any limit from 5 to 8 gives
the same pairs in Dauphin, give or take one.

Butler County, PA prints signing dates and correction types. With both hidden from the rule, 107 of
the 109 pairs it joins there are one loan (78 of 80 with an odd amount, 29 of 29 with a whole
thousand). With every lender there also hidden behind MERS, 111 of 115. The limits were
chosen on that same county, so this is not a fresh test.

In Dauphin it joins 212 papers, 184.7 million of principal that was counted twice. For 20 of them every paper on the parcel was read: 19 are one loan, and in one a
payoff came between the two papers, so it may be a second loan (one is open either
way).

**One payoff closes both papers** (`payoff_links.close_repeats`). The payoffs are read a second time
with each repeated loan as one loan. A payoff counts for it only when it fits every one of its
papers. One recorded before the last of them, or under 90 days after it, or by a lender only one of
them names, is a doubt: it closes neither this loan nor another. Only `paid` is taken from that
second reading.

In Dauphin 45 repeats had payoffs that fit both papers; this closes 39 of them, 4 that were
`likely_paid`, and 12 other loans on those lots that the repeat had left in doubt. All 55 were read
against the papers on the parcel and look right. The 6 left have a second loan the payoff may belong
to, or a payoff by another lender. In Butler, with its citations hidden, 46 of the 46 repeats it
closes are paid, and 57 of 61 with every lender hidden behind MERS. Three papers and two payoffs are
read as one loan and closed; if they were two loans or three, one may still be open.

The index stores each as an `instrument_refs` row of type `recorded_again`, from the later paper to
the earlier. **The rule wrote it; the recorder's index does not say so.** `v_parcel_equity`,
`leads`, `judgments_ranked`, the court judgment list and the claim package count the first recording
only.

A pair is made of two open papers. One payoff found for both keeps the pair; two payoffs, one for each
paper, do not, and a question about an earlier date then counts both, so it may state too much debt
for that date, never too little.

## Agreements that cite nothing

About 95,000 New York agreements cite nothing. One is tied (`signed_together`) to the one mortgage
signed and recorded on its own days, on a shared lot, by a borrower it names. Tested on the
agreements that do cite a mortgage, with the citation hidden, the mortgage picked was the cited one
in 90,727 of 90,946 (99.8%). It ties 42,312 agreements that cite nothing. Before, such a loan
counted at its new money alone: 5,000 for an agreement stating 55,000.

The rule needs the signing date. The search index stores it (`instruments.executed_on`) for sources
indexed after this change; an older index leaves these agreements untied.

## Reverse mortgages

A federally insured reverse mortgage is recorded twice: once to the lender and once to HUD. The two
are one debt (`hud_copy`) when the days, amount, borrowers and lots are the same and only one is to
HUD.

## Loans the index does not hold

The lien stack's `loans_not_held` lists the assignments and agreements on the parcel that tie to no
loan in the index. The loan behind them may be open at an unknown amount, and no total counts it.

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
| `v_parcel_equity` | `open_mortgages`, `open_principal` and the equity columns count a `recorded_again` loan once; `mortgages` counts papers |
| match, `mortgage_status` | `debt_uid`, `debt_open`, `debt_amount`, `debt_papers_amount`, `debt_same_as`, `debt_agreement`, `debt_note`, `debt_maybe_same`; `status` is unchanged |
| match, `debtor_summary` | `open_mortgages` still counts papers; `open_mortgage_debts` counts debts; `open_mortgage_amount` and `equity_est` count each debt once |
| liens ahead of a claim | `debts_ahead`, `papers_amount_ahead`; each lien says `counted` and `same_debt_as` |
