# Old mortgages with nothing recorded after them

A mortgage that was paid years ago but never released, or that the law no longer enforces, still sits
in front of our lien on paper. `equity.old_mortgages` makes the working list: old mortgages with no
payoff, no extension and no transfer on record, one clerk's index at a time.

```bash
uv run python -m equity.old_mortgages run wa.wahkiakum.recorder_index  # counts, and a private list
uv run python -m equity.old_mortgages show <mortgage ref>   # every paper that could bear on one loan
```

It reads stored records only and writes only to `data/derived/old_mortgages/`, which stays off
GitHub: the lists hold names. It refuses to run while a stored file of the county is missing here,
because a missing payoff would put a paid loan on the list.

**What the list says, and what it does not.** It says the index shows nothing after the loan. It
never says a loan is paid, unpaid or expired. The state's period is printed beside each loan as a
date to compare, with the statute, and no state's rule is approved yet (`approved_by: null` in
`config/old_mortgages.yaml`).

## How a loan gets on the list or stays off it

A later paper that cites the loan settles it. Any weaker tie (the same lot, the same borrower, the
same lender on another lot, one digit off in the page number) is a doubt, and one doubt is enough to
keep a loan off the list. The ties are listed at the top of `src/equity/old_mortgages.py`.

| What the index shows | Said of the loan |
|---|---|
| a payoff that cites it and names its borrower | `paid` |
| a payoff tied to it in a weaker way | `maybe_paid` |
| a notice of sale, a suit, or a trustee's, sheriff's or tax deed | `foreclosure` |
| a later deed from its borrower to its lender | `lender_took_land` |
| an extension, modification or amendment | `extended` |
| an assignment | `transferred` |
| a new trustee; or the loan is older than the index's steady payoffs; or its date is wrong; or it names no borrower | `cant_tell` |
| none of these | `nothing_on_record` |

Five rules came from checking loans by hand against every paper on their lots and under their
borrowers' names. Each has a test in `tests/test_old_mortgages.py`.

1. **A new trustee is a doubt.** One large lender's paper names a new trustee and releases the loan
   in the same document, and the clerk indexes only the new trustee. In Wahkiakum 84% of the new
   trustees named for other lenders were followed by a payoff within 400 days, against 27% for that
   lender's.
2. **A payoff can sit on the borrower's other lot.** When it names both the borrower and the lender
   it is a doubt for the loan.
3. **A date can be wrong.** Wahkiakum gave 96 papers the same recording day in 2008, among them
   papers numbered decades apart. A loan whose date does not fit its number is `cant_tell`.
4. **A family trust's "memorandum of trust" is not a mortgage**, though two West Virginia indexes
   file it as one.
5. **A payoff that gives only the loan's date** ("deed of trust dated 5/20/2013") cites no book and
   page, so it is a doubt for every loan of that borrower.

## Counts

Loans at least 12 years old in Wahkiakum, and at least 9 years old in West Virginia, where nothing
stored is older than 12 December 2016.

| | Wahkiakum WA | Cabell WV | Jefferson WV | Wirt WV |
|---|---:|---:|---:|---:|
| papers stored from | 1860 | Dec 2016 | Dec 2016 | Dec 2016 |
| payoffs steady from | 1997 | 2016 | 2016 | 2016 |
| old mortgages | 4,270 | 2,374 | 2,200 | 131 |
| paid | 0 | 1,514 | 1,600 | 60 |
| maybe paid | 3,796 | 193 | 22 | 28 |
| foreclosure | 158 | 40 | 47 | 2 |
| lender took the land | 9 | 14 | 2 | 1 |
| extended | 8 | 31 | 32 | 0 |
| transferred | 50 | 170 | 28 | 1 |
| can't tell | 193 | 3 | 6 | 1 |
| **nothing on record** | **56** | **409** | **463** | **38** |
| of those, past 35 years (the date when the paper states no due date) | no such date | 0 | 0 | 0 |

- **Wahkiakum** payoffs cite nothing, so none can be called `paid`. All 56 on the list were read by
  hand against the index; none has a payoff that the search missed. On 40 the owner today still
  shares the borrower's surname. On 19 the borrower has since deeded the land.
- **West Virginia**: 37 listed loans were read by hand. Two were family trusts' papers, now
  left out; the other 35 stand. These loans are nine or ten years old, so many are probably still
  being paid. None has reached the 35-year date. A short one may have reached the other date: a loan
  from 2017 that fell due in 2018 would have ended in 2023. The index prints no due date, so which
  ones did is "can't tell" until the papers are read.

## West Virginia's rule (draft, not approved)

Source: [W. Va. Code 55-2-5](https://code.wvlegislature.gov/55-2-5/), read on the Legislature's site
on 31 December 2026. The bill history there ends with House Bill 4030 of 1998.

| The mortgage or deed of trust | The lien ends |
|---|---|
| in effect on or after 1 July 1998, due date can be read from the paper | 5 years after the due date |
| in effect on or after 1 July 1998, no due date in the paper | 35 years after the paper's date |
| in effect before 1 July 1998, due date stated | 20 years after the due date |
| in effect before 1 July 1998, no due date stated | 35 years after the paper's date |

The words it rests on:

> (1) If the final maturity date of the obligation is ascertainable from the lien instrument, the
> lien expires five years after that date. (2) If the final maturity date of the obligation is not
> ascertainable from the lien instrument, the lien expires thirty-five years after the date of the
> lien instrument.

> (f) Nothing in this section extinguishes any lien which was reserved or created and in effect prior
> to July 1, 1998. With respect to any lien reserved or created and in effect prior to July 1, 1998,
> the lien is valid for twenty years after its stated maturity, or if no maturity date is stated in
> the lien instrument, for thirty-five years after the date of the lien instrument.

What stops or moves the clock:

- a suit to enforce the lien begun before it ends. Court records have to be searched, not only the
  clerk's index;
- an affidavit, extension notice or amendment recorded before the lien ends. The clerk must index it
  like the original. It gives 5 years after the new due date, or 35 years from the original paper's
  date when it prints no due date;
- recording the paper again, with a copy of the debt, inside the 35 years: 5 years after the due date;
- nothing else: the periods "may not be extended by any other method or by operation of law".

A loan paid in installments counts from its last installment. A loan payable on demand has no due date.

Two limits on using it:

1. **No West Virginia index prints the due date.** The paper itself has to be read before anybody can
   say which row applies. Until then the answer is "can't tell".
2. **A clean index is not a finding that the lien ended.** It is the reason to read the paper and
   search the court. A lawyer licensed there should confirm the rule before a lead relies on it.

Florida ([Fla. Stat. 95.281](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0095/Sections/0095.281.html)):
5 years after the due date, or 20 years after the paper's date when the record shows none.
Washington ([RCW 7.28.300](https://app.leg.wa.gov/rcw/default.aspx?cite=7.28.300)): no fixed period;
the owner may sue to clear a mortgage that is too old to foreclose.

## How far back each West Virginia clerk's index goes

Read from the clerks' public search pages on 31 December 2026 and 1 January 2027: one week of June
(two weeks or a month in the smallest counties) in a run of years. Only counts were kept. "Both from"
is the first June that shows trust deeds and payoffs together; it can be a year off either way.

An older loan is no use without the payoffs: before the payoffs start, every paid loan looks open.
So that year, not the oldest trust deed, is the earliest one worth loading.

| County | Both from | Load from | Hours | |
|---|---:|---:|---:|---|
| Boone | 1978 | 1985 | 5 | trust deeds are printed `TR DEED` until June 2017 |
| Brooke | 2011 | 2011 | 2 |  |
| Cabell | 1995 | 1995 | 3 |  |
| Fayette | 1993 | 1993 | 4 | trust deeds alone go back to 1982 |
| Gilmer | 1991 | 1991 | 4 | trust deeds alone go back to 1982 |
| Grant | 1996 | 1996 | 3 |  |
| Greenbrier | 2003 | 2003 | 2 | payoffs start between June and October 2003; trust deeds alone go back to 1890 |
| Hancock | 1998 | 1998 | 3 |  |
| Jefferson | 1901 | 1985 | 5 |  |
| Lewis | 2011 | 2011 | under 1 |  |
| Lincoln | 2003 | 2003 | 3 | trust deeds alone go back to 1998 |
| Logan | 1988 | 1988 | 5 | 1988 to 1990 prints trust deeds as `LIEN` |
| Marion | 1983 | 1985 | 5 |  |
| Marshall | 1996 | 1996 | 3 | payoffs go back to 1991, trust deeds to 1996 |
| Mason | 1985 | 1985 | 5 |  |
| Mineral | 1988 | 1988 | 8 |  |
| Mingo | 1990 | 1990 | 4 |  |
| Nicholas | 1934 | 1985 | 9 |  |
| Ohio | 1993 | 1993 | 4 |  |
| Pendleton | 2009 | 2009 | 1 | trust deeds alone from 2008 |
| Pleasants | 2003 | 2003 | 2 |  |
| Pocahontas | 1936 | 1985 | 7 | a few trust deeds from 1901 |
| Preston | 2001 | 2001 | 5 | payoffs alone from 2000 |
| Randolph | 2011 | 2011 | under 1 | payoffs go back to 1975, but trust deeds are missing from 1968 to 2010 |
| Ritchie | 1986 | 1986 | 5 |  |
| Roane | 1997 | 1997 | 5 |  |
| Summers | 2006 | 2006 | 2 |  |
| Taylor | 1975 | 1985 | 5 | payoffs alone from 1970 |
| Tucker | 2010 | 2010 | 1 | trust deeds alone from 2009 |
| Tyler | 1998 | 1998 | 5 |  |
| Wayne | 1991 | 1991 | 4 |  |
| Wirt | 2009 | 2009 | under 1 |  |
| Wood | 1989 | 1989 | 4 |  |

- **Load from** is never before 1985: a loan from 1985 with no due date ended in 2020. That
  cut-off is a suggestion, not a rule of the statute.
- **Hours** is from that year to 11 December 2016, where the stored records begin, at the loader's
  own pace: 11 to 15 seconds a week of records, measured in Greenbrier and Nicholas. All 33 come to
  about 127 hours. Each clerk has a separate site, so four can run at once, and the
  longest takes about 9 hours.
- **Doddridge** is stored but its site did not answer on either day, so its depth is unknown.
- Older payoffs often print no book and page (Greenbrier's of 2007 say only "RELEASE OF DEED OF
  TRUST"), so more of them will read `maybe_paid`.
- **The other 21 counties are not stored**, and their indexes were not opened:
  - robots.txt keeps automated readers out of the search: Barbour, Calhoun, McDowell, Morgan, Upshur,
    Wyoming.
  - a login, account or paid subscription: Berkeley, Hampshire, Hardy, Kanawha, Mercer, Putnam, Raleigh.
  - no search by recording date: Monroe, Wetzel. A captcha: Harrison, Monongalia.
  - not online: Jackson. Its clerk [says](https://jacksoncountyclerkwv.com/records/) the records are
    ready but the County Commission has not yet approved putting them online.
  - the clerk's page names no online index: Braxton, Clay, Webster.
