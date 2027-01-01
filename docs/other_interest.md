# Loans on a lot whose owner does not owe them

A gas company borrows against its leases, and the recorder lists every leased lot on the one
mortgage. In Butler County, Pennsylvania, one 2018 mortgage is on 13,228 lots, most of them homes.
The stack used to count such a loan as the homeowner's, which turned real equity into minus
hundreds of millions. Pipeline and utility easements read the same way.

`equity.matching.other_interest` takes a mortgage for one of these only when the records show it:

- it is on at least 10 lots;
- the deeds around its date put at least 10 of them with different owners, none sharing a name with
  a borrower;
- a borrower's name says energy, oil, gas, a pipeline, mining or the like ("resources" only on 100
  lots or more; "coal", "gas" and the like not beside a word such as homes, creek or church). Without that, a parent company borrowing on lots its subsidiaries hold, or a
  landlord whose purchase deeds aren't loaded, would look the same;
- its borrowers are named in a deed of, or as owner of, at most 1 in 10 of the lots with a known
  owner. So a developer's or landlord's loan on its own lots stays counted.

Mineral, royalty, lease and right-of-way deeds don't say who owns the surface, so they only count
as naming the borrower. A loan with a borrower whose name isn't loaded stays counted.

| The lot's papers | What happens |
|---|---|
| name one of the borrowers | an ordinary open mortgage, counted |
| name only other people | listed in `other_interest_loans`, `holder_known` true, in no total |
| name nobody | listed there with `holder_known` false, and the lot's equity is left unknown |

`compact` and `pull` write the table `other_interest_lots`. `parcel_equity.other_interest_loans`
counts the open ones, and the title report names each under its gaps. The leads, the ranked
judgments, the court judgments and the claim package's transfers treat them the same way: left out
where the owner is someone else, and an unknown amount where the owner can't be told. So does the
weekly matcher (`mortgage_status.other_interest`, `debtor_summary.other_interest_loans`), which also
reads the tax roll's owners and places no such loan ahead of a claim. On 2,000 random Butler lots it
gives the index's answer on every one. What the lease or easement does to the lot's value is not in
the records.

## Checked

Butler has 27 such mortgages. All 27 borrowers are gas, pipeline or energy companies. They were on
about a third of the lots with any mortgage (every mortgage on over 100 lots but one; that one names
the landowners themselves as borrowers, and stays counted). The Dauphin and Westchester pilot
indexes have none.

60 Butler lots were drawn by hash and read by hand before scoring: 44 were fully right before this
rule and 59 after. The rule was written after seeing those misses, so 50 more were drawn with the
rule frozen and the hand answers saved first: 39 fully right before, 49 after. Fully right means the
open loans, the company loans and the financing statements on the lot all match. The lot's value
was not checked.

The same work turned up an older fault in `parcel_equity`: a mortgage on several lots was counted
once per lot on each of them. One loan on 14 lots read as 14 loans. It now counts once.

## Limits

- A company loan on fewer than 10 lots, or whose lots show fewer than 10 different owners, stays
  counted. Both misses above are such loans.
- A paper that says "other interest" is read by its borrower's name, not its text: the loan papers
  themselves are not read.
- A stack as of a past date uses today's list, which reads deeds recorded since.
