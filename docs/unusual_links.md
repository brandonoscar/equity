# Searches for unusual links

Nine saved searches that connect a debtor to someone or something the debt record does not mention. Each row cites the
records behind it. **Every row is a lead. None of them shows that anyone owes.**

Run one over the search index:

    uv run python -m equity.rules.searches --index --search co_borrower_not_on_debt --param state=FL

Results go to `data/derived/index/searches/<name>.parquet` (private, never committed).

| Search | What it finds | Rests on |
|---|---|---|
| `two_debtors_co_own_parcel` | Two people named together on a debt or bankruptcy who co-own a parcel | two full names |
| `co_borrower_not_on_debt` | Someone who signed the debtor's mortgage but isn't on the debt | one name |
| `ucc_co_debtor_not_on_debt` | Someone who pledged business assets with the debtor but isn't on the debt | one name |
| `grantee_at_debtor_company_address` | A buyer of the debtor's land who shares an address with the debtor's company | one name and an address |
| `debtor_companies_share_address` | Companies in debt that share one mailing address | an address |
| `debtors_repeatedly_together` | Two debtors who keep appearing on the same documents | two names, 3 or more documents |
| `debtor_on_permit_for_others_land` | A debtor named as owner on a permit for land titled to someone else | one name and a parcel |
| `garnishee_in_other_cases` | A bank or employer garnished for this debtor and for others | one name |
| `debtor_company_sponsors_plan` | A debtor company that files a federal benefit plan, with its tax number | company name, ZIP shown |

## Rules they share

- A debt is open when no recorded release cites it. A payoff that cites nothing is not seen, so check for one by hand.
- Court judgments are included, but whether they were paid is often not in the data (`debt_basis` says `court`).
- Two forms of one name, such as with and without a middle initial, count as one person.
- Shared offices are left out: more than 50 names at an address (`max_names_at_address`).
- Restricted debt kinds are left out. `state` is required.

## Tried on real records (2026-12-27)

One Florida county's recorder index, 402,826 documents. Counts only.

| Search | Rows | Seconds | What it showed |
|---|---:|---:|---|
| `co_borrower_not_on_debt` | 3,331 | 0.6 | 1,260 rows have a debtor name with one co-signer. The rest are weaker: `co_signers_under_name` shows how many different people signed with that name |
| `debtors_repeatedly_together` | 1,637 | 1.6 | 62 pairs share no debt on record. They sort first. Banks and trustees still appear among them |

The first try of the second search was flooded by banks and utilities, so names on more than 100 documents are now left out.

**No hit rate was measured for these two.** Checking whether two records are the same person needs the documents.

**Two names together** was tested on 2026-12-27 with the same rule: joint bankruptcies against co-owners of one parcel in 10 counties. It matched 6,021
cases, with about 1.4% estimated wrong (matches to courts in other states, scaled). With both middle initials agreeing: 2,679 cases, about 0.2%. One name
alone was about 68% wrong. Family names cluster locally, so the true rate may be higher. That test did not run through this file.

The other six passed on made-up data only. The county above prints no addresses, garnishees or permits.

## Not built

| Idea | Why |
|---|---|
| Same officer behind a dissolved company and a new one | `possible_successor_company` already finds companies formed after a debt by the same people |
| Surety on a debtor's licence bond | No loaded source stores the surety as a party |
| Debtor named as a creditor in someone else's bankruptcy | The bankruptcy data stores the filers only, not their creditors |
