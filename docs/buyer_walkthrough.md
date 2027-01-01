# A buyer's walk: 25 real judgments, from search to packet

On 2026-12-30 we took 25 real Westchester County (NY) judgments through the steps a buyer
would take, and wrote down every place they got stuck. This page has counts only. The packets
name real people and stay in private storage.

**What we used:** a sample of one filing day in five (20,760 judgments in 14,601 court files),
the county's property roll, and its land index since December 2016. We took the first 25 court
files that search lists at identity grade A and $30,000 or more.

## The steps

1. Search: `uv run python -m equity.search --judgments NY --grades A --min-amount 30000`
2. Sheet: `uv run python -m equity.lead_export intake --run NY`
3. Packet: `uv run python -m equity.claim_package <judgment_ref> [--debtor <debtor_ref>]`.
   It writes the full packet, one printable page, and `_brief.html`, the two-minute page.

## How the eight questions came out

| Question | Answered | Partial | Can't tell |
|---|---|---|---|
| 1 What is owned | 25 | 0 | 0 |
| 2 Who enforces it | 0 | 25 | 0 |
| 3 Against whom | 24 | 1 | 0 |
| 4 What could defeat it | 0 | 25 | 0 |
| 5 The evidence | 0 | 25 | 0 |
| 6 The first step | 25 | 0 | 0 |
| 7 What is left | 0 | 25 | 0 |
| 8 The alternatives | 0 | 25 | 0 |

"Partial" means some facts are there and the packet names the ones that are not. Question 6 is
answered when the packet names what to do next, so it always is while anything is missing.

## Where a buyer got stuck

Worst first. "Fixed" means fixed in the pull request that added this page.

| # | What happened | How often | State |
|---|---|---|---|
| 1 | **Paid judgments listed as open.** The index does not load the court's own "satisfied" records | 11 of the first 25 files search listed had a satisfaction on record | Open: PR 415 loads them |
| 2 | **The wrong amount against the wrong person.** One court file can hold dozens of judgments against different people. Search adds them up and shows the total against each name | 5 of 25. The worst read $750,908; that debtor's own judgment was $2,073.73, and it was paid | Packet fixed. Search still shows the total |
| 3 | Every lead failed (grade F) once the licensing check had run, because its question is not answered yet | Not in this walk (the check has not run on the pilot): found in the code | Fixed: reads "unknown" |
| 4 | Amount owed today not worked out: the court prints no interest rate and no state rate is approved | 20 of 25; the other 5 were paid | Needs a decision on the state rate |
| 5 | Can't tell what is ahead. The county's index has no amounts and no parcel numbers | 25 of 25 | Partly fixed: records under the same name are listed as leads. 17 of 25 had some: 9 a mortgage, 5 a deed out after the judgment, 2 a federal tax lien |
| 6 | Can't tell who holds the judgment now | 25 of 25 | Open: no assignments loaded for this court |
| 7 | Can't rule out bankruptcy: the four New York courts' history is not loaded in the pilot | 25 of 25 | Open |
| 8 | A co-owner is on the title, and the packet did not say so | 8 of 25 | Fixed: named as a gap |
| 9 | Homestead is not on the roll we load | 25 of 25 | Open |
| 10 | No docket, so no proof the debtor was served | 25 of 25 | Open |
| 11 | "Other judgments against this debtor" is always empty: each filing is its own debtor record | 25 of 25 | Open: search the name |
| 12 | Search prints a judgment once per parcel and per debtor | 63 rows for 31 files | Open |
| 13 | A freshly built index has no judgment list until `search_index compact` is run | once | Open |
| 14 | A transcript's case number is the county clerk's, not the first court's | 21 of 100 judgments checked | Fixed: the sheet says so |
| 15 | The sheet listed every debtor of a court file on each of its judgments, with their parcels and other debts, and grew to 632 MB | 6,266 of 16,896 rows | Fixed: only the debtors the court prints on that judgment. 18 MB |

## The sheet

For 100 stored Westchester judgments picked at random, the court prints a court and a case
number on all 100. The sheet fills both on all 100, and no number differs from the source. The
court prints no interest rate on any of them, so that column stays blank.

## A second look

A reviewer then tried to break the packet on made-up cases. It found ways a packet could say
"nothing found ahead" while a mortgage was on record, show a paid judgment as open, or let a
later fact into a packet for a past date. Each is fixed and has a test. None of them changed
the 25 packets above.

## Reading a two-minute page

It fits one sheet for 24 of the 25. Each line carries a number that points to its record and
the date we last read it. A line that starts "can't tell" is a gap in our data. It never means
"no". Records listed under "the same name" are leads to check: they are not proof it is the same
person or the same property, and they are never subtracted from anything.

## The same walk in a second county: 25 Dauphin County (PA) company judgments

Same steps on 2026-12-30: all 84,879 stored judgments, the property roll, and the recorder's
index. We took the first 25 files of $30,000 or more where the debtor company's name owns
property in the county.

| Question | Answered | Partial | Can't tell |
|---|---|---|---|
| 1 What is owned | 16 | 9 | 0 |
| 6 The first step | 25 | 0 | 0 |
| 7 What is left | 0 | 0 | 25 |
| 2, 3, 4, 5, 8 | 0 | 25 | 0 |

What was new here, worst first:

| # | What happened | How often | State |
|---|---|---|---|
| 1 | **The packet said "nothing found ahead" when no land record could reach any parcel.** The recorder writes `35-040-061-000-0000`, the roll writes `35-040-061` | 0 of 323,460 land-record links reach the roll | Packet fixed: it says it can't tell, and why. The numbers still need a rule |
| 2 | One court file lists the same amount against the same debtor more than once, so adding them up would double the debt | 9,311 times | Fixed: counted once in the packet, and marked on the sheet |
| 3 | The amount search shows is not what that debtor's own judgments add up to | 5 of 25 | Packet fixed, and it lists each amount |
| 4 | The court prints no debtor address, so no judgment is tied to a property on the sheet. A company name match is grade B: a person must check it | 0 of 68,714 rows linked; 1,563 have a match to review | Open |
| 5 | The roll gives land and building values but no total, so no equity can be worked out | 25 of 25 | Fixed: both are shown, not added up. Using them needs a decision |
| 6 | The recorder's index starts in December 2016, and the packet did not say an older mortgage would not show | whole county | Fixed: it gives the start date |
| 7 | The long packet and the printable page still showed "senior $0" where the two-minute page said it can't tell | whole county | Fixed: every version now says it can't tell, and why |
| 8 | Records that start after the judgment, or a second recorder whose numbers don't join, still gave a net | made-up cases | Fixed: both say can't tell; the share of numbers not on the roll is shown from 5% up |

**What a parcel number rule would show.** On a private copy we dropped the recorder's ending
`-000-0000`. Then 320,856 of the 323,460 links (99.2%) reach the roll. On 48,833 of 50,764 lots
(96.2%) the buyer on the newest deed and the owner on the roll share the first word of their
name. Of the 25 leads, 10 then show a debt ahead, with 17 mortgages between them. Without the
rule no mortgage shows on any of them.
