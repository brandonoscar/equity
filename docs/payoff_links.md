# Tying a county's payoff papers to its mortgages

`equity.matching.payoff_links` says which mortgages a recorder's payoff papers (satisfactions) pay
when the papers name no loan. It is on for one source, Dauphin County, PA
(`config/payoff_links.yaml`), and changes the search index only, when it is built or compacted.

Dauphin's index prints no loan number, book and page, or earlier document on any paper (0 of
341,319). What a payoff has is its parcel, borrower, releasing party and date.

## The rule

The pairing is `release_links` (`docs/release_links.md`), the rule the weekly match uses, with its
purchase-deed and JR/SR checks: same parcel, loan recorded on or before the payoff, a shared
borrower, and a releasing party that is the lender, its assignee, or MERS on both. One payoff pays
one loan, and a loan is closed only when every reading needs it paid. On top of that:

- Only the codes that pay a loan off count: `SATP`, `DIS`, `DISC`. `REL MTG` (4,809 papers) frees
  part of the land: 63% are recorded within 30 days of a deed by the same borrower somewhere in the
  county, against 23% of satisfactions. `TERM` ends a UCC filing. `REL` is any other
  release: of 33 that fit an open loan, about one reads as a payoff. Most come with a `REL MTG`, a
  divorce deed or a loan assumption, and free rents, some land or one person.
- An assignment that names no loan counts when its assignor holds a loan on that parcel. When it
  could be of several loans there, a payoff by the assignee is only a doubt. One timeshare parcel
  has over 700 loans by one lender; read as sure, its assignments closed 701 of them by counting.
- A payoff under 90 days after a loan never closes it, nor helps close another. `release_links`
  allows one when the borrower's purchase is on record; in Butler that was right 121 times in 164.
- The payoff is named only when no other, even a doubtful one, could be it.

Names printed differently on the two papers:

- **Signed for by someone.** `BY AIF`, `BY POA` (an attorney in fact) or `BY TR` (a trustee) after a
  name is left off.
- **A company's form.** `L.L.C.` and `LIMITED LIABILITY COMPANY` are read as `LLC`, `L.P.` as `LP`.
  `TESTFIRM REALTY` is near `TESTFIRM REALTY LLC`, and `CORP` near `CORPORATION`, under the same
  limits as the next line. `LLC` and `LP` or `INC` are never near, and neither are a company and the
  person it is named for (`PAT SMITH LLC`, `SMITH, PAT`). A name printed with no comma is taken for
  a person's when it has three words or fewer, a first name among them and no company word. A person
  printed with no comma under a first name the census lists lack is still read as a company.
- **A letter or an initial off.** `SOENCER B` is read as `SPENCER B`, `RALPH` as `RALPH C`, `LEE W`
  as `LEE WILLIAM`, `NAOH BANK` as `NOAH BANK`, when the payoff's exact name is on no loan of 90
  days or more there and it fits one loan only. Not near: two different initials, numbers, a
  letter in a company's name, two real first names (`JOAN`, `JOHN`), and lenders that share only a
  common word (`CITY BANK`, `CITI BANK`).
- **The lender was taken over or renamed.** `config/bank_successors.yaml` lists the old name, the
  new one, the day and where it was read. A payoff by the new name counts for the old lender's
  loan from that day on. Add a bank only with a source that states the day.

| Status | Meaning | Counted open? |
|---|---|---|
| `paid` | every reading needs it paid | no |
| `likely_paid` | a payoff fits, but its releasing party is not shown to hold the loan, or only one paper prints a JR or SR | yes |
| `recent_loan` | the payoff came under 90 days after the loan; more likely an older loan's | yes |
| `one_of_n` | payoffs pay some of these loans, and which ones is unknown | yes |

A mortgage with no row has no payoff that could be its own in the loaded records.

## Dauphin (2027-01-01, on a private copy of the index)

| | Mortgages |
|---|---:|
| All | 97,839 |
| `paid` | 33,070 |
| **Still counted open** | **64,769** |
| of those: no payoff found | 54,354 |
| `recent_loan` | 5,451 |
| `likely_paid` | 2,171 |
| `one_of_n` | 2,793 |
| open papers that repeat another open one (`docs/same_debt.md`) | 170 |
| **Loans counted open** | **64,599** |

Before the rules for names printed differently, 30,500 were `paid`; before `BY TR` and company forms,
32,841. Those two closed 133 more loans and reopened none. For 30 of them every paper on the parcel was
read: all 30 look right. Reading a loan recorded twice as one loan (`docs/same_debt.md`) closed 54 more
loans, on 96 papers.

There are 99,506 papers with a payoff code. The records start on 2016-12-12, so a large share pay
older loans that are not loaded. **An open mortgage here means "no payoff could be tied to it",
not "unpaid".** `basis` for the paid ones: lender 19,020, MERS 12,778, assignee 894, purchase 378.
For 8,185 which payoff paid it is unknown: `first_on` and `last_on` bound the day.

## How often it is right

Butler County, PA (`pa.butler.recorder_index`) starts on the same day and its satisfactions do
cite the loan they pay. The rule ran on them with the citation hidden. "Right" means some
satisfaction cites that loan. As in Dauphin, one name per side was kept.

| Status | Loans | Right |
|---|---:|---:|
| `paid` | 13,552 | 13,375 (98.7%) |
| `likely_paid` | 4,200 | 3,971 (94.5%) |
| `recent_loan` | 2,243 | 637 (28.4%) |
| `one_of_n` | 2,100 | 1,480 (70.5%) |

This is before loans recorded twice are read as one; the check of that step is in `docs/same_debt.md`.

The payoff named is the one that cites the loan in 98.5% of 11,697. The 90-day rule was checked on
this same data, not on a county held back.

Butler never prints MERS, and Dauphin does on most loans, so the 98.7% does not carry over as it
is. Two stand-ins, again on Butler: with half the lenders reprinted as MERS, `paid` is right 98.3%
(MERS ties alone 97.9%); with every lender reprinted as MERS, 96.3%. Dauphin's own rate has not
been measured directly. At 96% to 98.5%, 490 to 1,320 of the 33,070 would be closed in error.

**What Butler cannot test: bank takeovers.** Its satisfactions carry the old lender's name. The check
is the day itself. In Dauphin, payoffs by the new bank that fit an old bank's loan (same parcel and
borrower, 90 days or more later) were recorded 5 times before the takeovers and 988 times after.

### Whole parcels read by hand

After the rules for names printed differently were fixed, 60 Dauphin parcels with a loan, payoff or
lien were drawn and answered before they were scored: which loans are still open. 59 of 60 came out
right (98%), 56 with the rules before. The one miss is a 52-day-old home equity loan, paid when the
house was sold and left `recent_loan`. Two earlier draws of 40, which were used to find the fixes,
stand at 39 and 37. This checks the loans only: Dauphin has no property value, so no equity.

### Hand check in Dauphin

Drawn in a fixed hash order and read against every paper on the parcel. The names are private.
This is the same index the rule reads, not the paper images.

| | Right | Wrong | Can't tell |
|---|---:|---:|---:|
| `paid` (59) | 57 | 0 | 2 |
| `likely_paid` (8) | 6 | 1 | 1 |

The one wrong: MERS released a loan made by a credit union, six weeks after a refinance; an older
loan fits better. In 10 `recent_loan` cases, 8 read as an older loan's payoff and 2 as this loan's
own. The same reading found a 54-day-old loan closed by a payoff that was probably an older
loan's, bought with its bank; that led to the 90-day rule above, and such loans now stay open.

## Where it shows

- `payoff_links`: one row per mortgage with a possible payoff (`status`, `release_uid`, `basis`,
  `candidates`, `releases`).
- `instrument_refs`: a `releases` row for each `paid` mortgage, so everything that reads releases
  counts it closed. `from_uid` is NULL when which payoff paid it is unknown.
- The lien stack and title report: `release_link`, and the reason in words beside the release. As
  of a past date, a loan paid by an unknown one of several payoffs stays open (`date_unknown`) until
  the last of them is recorded.
- `parcel_equity.open_mortgages_maybe_paid`: open mortgages on the parcel with one of the uncertain
  statuses. Until they are settled, `open_principal` is a ceiling on what is owed.

## Turning it off

Take the source out of `config/payoff_links.yaml`. The next build or compact deletes what the rule
wrote for it, in both tables.
