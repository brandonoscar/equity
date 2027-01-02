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
| a payoff tied to it in a weaker way; or a later deed from its lender to its borrower | `maybe_paid` |
| a notice of sale, a suit, or a deed by a trustee, a sheriff, a court officer, the tax collector or the State Auditor | `foreclosure` |
| a later deed from its borrower to its lender | `lender_took_land` |
| an extension, modification, amendment or assumption; or an agreement that cites the loan | `extended` |
| an assignment | `transferred` |
| a new trustee; or a sale under the borrower's earlier loan of land that no paper describes; or the loan is older than the index's steady payoffs; or its date is wrong; or it names no borrower | `cant_tell` |
| none of these | `nothing_on_record` |

These rules came from checking loans by hand against every paper on their lots and under their
borrowers' names. Each has a test in `tests/test_old_mortgages.py`.

1. **A new trustee is a doubt.** One large lender's paper names a new trustee and releases the loan
   in the same document, and the clerk indexes only the new trustee. In Wahkiakum 84% of the new
   trustees named for other lenders were followed by a payoff within 400 days, against 27% for that
   lender's.
2. **A payoff can sit on the borrower's other lot.** When it names both the borrower and the lender
   it is a doubt for the loan.
3. **A date can be wrong.** Wahkiakum gave 96 papers the same recording day in 2008, among them
   papers numbered decades apart. A loan whose date does not fit its number is `cant_tell`.
4. **A family trust's "memorandum of trust" is not a mortgage**, though five West Virginia indexes
   file it as one.
5. **A payoff that gives only the loan's date** ("deed of trust dated 5/20/2013") cites no book and
   page, so it is a doubt for every loan of that borrower.
6. **In Georgia a payoff is often a deed back.** The lender gives the borrower a quitclaim deed and
   records no cancellation. A later deed from the lender to the borrower is a doubt.
7. **A payoff can cite the loan's assignment, or the paper recorded with the loan** (an assignment of
   rents, a notice), in place of the loan. The first settles the loan the assignment cites; the second
   is a doubt for the loan recorded the same day in the same book.
8. **A number in a citation can be wrong.** A payoff that gives the loan's page where the book belongs,
   or a page where the index holds nothing, is a doubt when it names the same borrower and lender. So
   is one that prints the loan's own date beside another book and page.
9. **A mortgage recorded again** (corrected, or renewed with the same lender) shares the payoff of the
   one it cites.
10. **A surname and an initial are not enough** where both first names are printed and differ, where
    both papers print a lot and share none, or where two companies share only trade words
    ("PROPERTY MANAGEMENT").
11. **A "trust deed" or a "trustee's deed" in Georgia, Ohio, South Carolina or Florida is a family
    trust's paper**, neither a loan nor a foreclosure: loans there are mortgages or security deeds.
12. **A trustee is not the lender.** A West Virginia deed of trust names a trustee, usually a lawyer who
    serves many banks. The same lawyer on two loans does not make them one lender's. Greenbrier and Grant
    often index only the trustee, so who lent the money is "can't tell" there without the paper; the list
    marks those loans `lender_is_only_a_trustee`.
13. **West Virginia's tax and court sales are filed as plain deeds.** The seller is the State Auditor or a
    deputy or special commissioner. Such a deed naming the borrower counts as a foreclosure.
14. **A pledge of the rents is neither a loan nor a transfer**, though clerks file it as both. What
    releases it is a doubt for the loan recorded the same day.
15. **An extension can be filed as a plain "agreement" or "contract".** Wirt does it with extensions,
    Georgia with loan assumptions. A change to a lease, a covenant, a right of way or a power of attorney
    extends no loan.
16. **A modification recorded the same day as the loan is about another loan**, often the first mortgage
    beside a second one from HUD.
17. **Clerks print a book and page in many shapes** (`BK-12 PG-34`, `912/34`, `912@34`). A paper that
    cites a book and page not held here is about another loan, and its names alone are no doubt.
18. **An affidavit or a financing statement filed as a trust deed lends nothing.**
19. **A sale under the borrower's earlier loan closes the later one too.** Many homes bought from 2005 to
    2008 carry two loans of one day; the lender of the first sold the home, and the report of that sale
    cites the first only. In West Virginia such a sale normally ends what was recorded after it, so the
    second loan is `foreclosure` (`earlier_loan`). It needs the borrower's name, a completed sale (a
    notice is not enough) and an earlier loan in the citation. A loan recorded before the one sold under
    stays on the list, unless its lender had let that one go first (a subordination).
20. **It also needs the same land.** Every subdivision has a lot 6. The two descriptions must share a lot,
    a unit or a measured area, or be the same words, and must not print different blocks or place names.
21. **A title is no part of a name.** Cabell prints what a person signs as inside the name, so two
    strangers "BY ATTORNEY IN FACT" shared two words. That gave 344 of Cabell's loans the wrong status and
    kept 151 of them off the list.
22. **A payoff can cite a stranger's loan.** When the page it cites holds somebody else's loan, it is a
    doubt for a loan of the borrower it names: the one in the same book or one digit off, else any that no
    other paper closed. The whole name must agree. A release that cites a book of liens or deeds is not
    one of these.
23. **Jefferson's clerk prints "COULD NOT RELEASE, INCORRECT REFERENCE"** on a payoff that cites the wrong
    page. Such a paper is read the same way, unless the note says that the loan is another county's.
24. **A copy that says "RERECORDED" and cites nothing** shares the payoff of the borrower's loan of the
    year before, unless the two print different land or different amounts.
25. **A sale under an earlier loan, where no paper prints the land, is a doubt.** Jefferson's entries from
    before 1994 describe no land, so whether the later loan was on the land sold is "can't tell".
26. **A lot can have a letter** (`D-40`, `DP 60`, `LOT E`). Those are compared like numbers.
27. **A "trust deed" in a book of payoffs is a payoff** that got the wrong type. Cabell has fourteen.

Shown beside a listed loan, without taking it off the list: a later mortgage between the same borrower and
lender (often the one that replaced it), any other later paper naming both, and a notice that cites the
loan and changes nothing.

## Counts

Run on 1 January 2027 on the stored records. Wahkiakum goes back furthest, Jefferson to 1 January 1985
and Cabell to 1 January 1995. The others start on 12 December 2016 or later, so their loans are seven
to ten years old and no older.

| County | Loans at least | Old mortgages | Paid | Maybe paid | Foreclosure | Lender took the land | Extended | Transferred | Can't tell | **Nothing on record** |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Wahkiakum WA | 12 years old | 4,270 | 0 | 3,794 | 159 | 9 | 8 | 50 | 194 | **56** |
| Cabell WV | 12 years old | 85,225 | 73,177 | 2,516 | 3,803 | 450 | 290 | 1,295 | 147 | **3,547** |
| Jefferson WV | 12 years old | 94,775 | 72,871 | 12,926 | 3,842 | 1 | 420 | 1,195 | 139 | **3,381** |
| Greenbrier WV | 9 years old | 1,142 | 670 | 275 | 16 | 0 | 10 | 14 | 1 | **156** |
| Grant WV | 9 years old | 311 | 179 | 10 | 1 | 0 | 1 | 5 | 1 | **114** |
| Tucker WV | 9 years old | 248 | 136 | 18 | 6 | 1 | 1 | 2 | 0 | **84** |
| Pendleton WV | 9 years old | 206 | 118 | 5 | 8 | 0 | 2 | 0 | 4 | **69** |
| Pleasants WV | 9 years old | 185 | 114 | 3 | 6 | 0 | 1 | 2 | 2 | **57** |
| Wirt WV | 9 years old | 131 | 60 | 24 | 2 | 0 | 2 | 2 | 1 | **40** |
| Dougherty GA | 7 years old | 4,927 | 2,428 | 289 | 235 | 18 | 6 | 408 | 0 | **1,543** |
| Newton GA | 7 years old | 12,887 | 8,174 | 578 | 289 | 22 | 6 | 859 | 0 | **2,959** |
| Crawford OH | 9 years old | 1,082 | 684 | 21 | 8 | 0 | 13 | 19 | 0 | **337** |
| Meigs OH | 9 years old | 490 | 326 | 28 | 6 | 0 | 5 | 6 | 0 | **119** |
| Noble OH | 9 years old | 373 | 246 | 8 | 0 | 1 | 4 | 1 | 0 | **113** |
| Pickens SC | 9 years old | 3,383 | 2,292 | 100 | 9 | 3 | 49 | 58 | 0 | **872** |
| Gadsden FL | 9 years old | 781 | 427 | 37 | 59 | 3 | 14 | 27 | 2 | **212** |
| Wakulla FL | 9 years old | 1,002 | 0 | 868 | 11 | 3 | 13 | 20 | 0 | **87** |
| All seventeen | | 211,418 | 161,902 | 21,500 | 8,460 | 511 | 845 | 3,963 | 491 | **13,746** |

What the list means in each state, with its period beside it:

- **Wahkiakum**: payoffs are steady from 1997 and cite nothing, so none can be called `paid`. All 56 on
  the list were read by hand against the index; none has a payoff that the search missed. On 40 the owner
  today still shares the borrower's surname. On 17 the borrower has since deeded the land.
- **West Virginia**: 7,448 listed. 117 of them, all in Jefferson and recorded from 1987 to 1991, are past
  35 years, the period for a loan whose paper states no due date. The index does not print that, so which of
  them ended is "can't tell" until the papers are read. Most home loans state one: a 30-year loan from
  1987 fell due in 2017, and its lien would run to 2037. Cabell's oldest, from 1995, reach 35 years in
  2030. On 245 the index names only a trustee and not the lender, nearly all in Greenbrier (128) and
  Grant (97).
- **What the longer records changed in Cabell and Jefferson**: on ten years the lists held 538 and
  494 loans, all from 2016 and 2017 and most of them likely still being paid. Now they hold 2,488 and 2,234
  from before 2012, and 406 and 348 from before 1 July 1998, where the older half of West Virginia's rule
  applies. Between 1% and 8% of the loans of each year to 2011 are listed, and 12% to 18% of those after.
- **Jefferson before 1992**: most payoffs cite nothing, so 62% of those loans are `maybe_paid`. The payoffs
  are steady from 1987, so the 22 loans from 1985 and 1986 with nothing after them are `cant_tell`.
- **Georgia**: all 4,502 listed are past seven years from the day they were recorded. That is the whole
  period only when the deed states no due date, and most home loans state one, so which ones ended is
  "can't tell" until the deeds are read. 759 have a later loan between the same borrower and lender.
- **Ohio and South Carolina**: the periods are 21 and 20 years, so nothing stored is old enough. These
  1,441 are loans to watch, or to ask about when the land sells. In Pickens the owner today still shares
  the borrower's name on 571, and the borrower has sold since on 127.
- **Florida**: 5 years after the due date, or 20 with none on record. Same question as West Virginia.
  Wakulla's payoffs cite nothing, so none can be called `paid`.

**No stored index prints the due date**, so no loan on any list is called expired.

**Checked by hand.** Each fresh sample was read against every later paper naming the borrower.

- Wahkiakum's whole list.
- 36 listed loans from seven counties, before the five newest West Virginia counties: all 36 stood.
- 56 listed loans from those five and Cabell: 55 stood. The other was an affidavit filed as a trust deed;
  such papers are now left out.
- 50 listed loans from Cabell and Jefferson on the longer records, after the last three rules above: 49
  stood. The other prints that it belongs in Berkeley County's records.
- 56 listed loans from Jefferson once it went back to 1985: about 13 had a later paper that the search
  missed. Rules 22 to 27 come from them. Then 72 fresh ones, 56 from Jefferson and 16 from Cabell: no
  paper was missed. On two, partial releases may cover all the land, and the list marks them.
- 30 loans that Jefferson's list lost to the earlier-loan rule: all 30 homes had been sold that way.
- More than 250 others while the rules above were being fixed.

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

## The other states' periods (not approved)

**Georgia** ([O.C.G.A. 44-14-80](https://law.onecle.com/georgia/title-44/44-14-80.html), read on a mirror;
the official site was not open to us, so later amendments are unknown). The land goes back to the borrower:

- 7 years after the due date stated in the recorded deed;
- 7 years after the deed's date when it states no due date;
- 20 years after the deed's date, if that is later, when the deed says the lender's interest is
  perpetual or indefinite.

A foreclosure begun before then prevents it. So does a renewal signed by the borrower and recorded.

**Ohio** ([R.C. 5301.30](https://codes.ohio.gov/ohio-revised-code/section-5301.30)): 21 years after the
mortgage's date or its stated due date, whichever is later. The lien then ends only as to later
good-faith buyers and lenders. Filing it again with an affidavit starts a new 21 years.

**South Carolina** ([S.C. Code 29-1-10](https://www.scstatehouse.gov/code/t29c001.php)): 20 years after the
due date, or after the mortgage's date when it states none. A payment or a written acknowledgment noted on
the record starts a new 20 years. Liens on a utility's land do not end this way.

**Florida** ([Fla. Stat. 95.281](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0095/Sections/0095.281.html)):
5 years after the due date, or 20 years after the paper's date when the record shows none.

**Washington** ([RCW 7.28.300](https://app.leg.wa.gov/rcw/default.aspx?cite=7.28.300)): no fixed period;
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
- **Loaded since**, all on 1 January 2027: Cabell back to 1 January 1995 (497,806 documents, 164 MB) and
  Jefferson back to 1 January 1985 (472,168 documents, 165 MB). Asking for four weeks at a time took
  Cabell 1 hour 20 minutes, not 3 hours, and half the download of single weeks.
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
