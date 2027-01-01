# Federal records to a person, a county and a parcel

**How to read the numbers.** *Measured* = run here on stored files on 2026-12-28 (564 MB read; script names such as `t21.py` are scratch files that are not kept in the repo). *Quoted* = from the PR or doc linked. *Estimated* = worked out, method given. "By chance" = the same rule run on names that should not match (courts in other states, swapped couples, or another county's debtors), divided by the real hit rate. That overstates error for companies, since national firms own land in many states.

## 1. Ranked link opportunities

### Takeaway
Federal civil judgments are a small prize: 36,319 since 2016-12-11, and only 15% name a person in full. The large, accurate, labor-bound link is **two people named together, tied to the parcel they co-own**, run on bankruptcies and recorded federal tax liens in every county. The key exists (PR 333) but finds nothing in counties that print both owners in one line.

### Cited Findings

| Rank | Link | Measured hit rate | Wrong by chance | Size of the prize | Work |
|---|---|---|---|---|---|
| 1 | Two debtors = two co-owners of one parcel, reading one-line owners ("A & B") | Federal tax liens, Newton GA: 25 of 216 couples (11.6%). Other non-property-tax executions: 131 of 1,922 (6.8%). Bankruptcies, Lucas OH, Toledo case numbers: 11 of 127 (8.7%) | 0 of 1,351 swapped couples; 0 of 695 couples from Gadsden FL liens; 3 of 17,210 bankruptcies in other states (about 0.2% of matches) | About 4.9 million joint bankruptcies (estimated) plus couples on 288 recorder indexes | Large: one unit per owner list |
| 2 | Company debtor: exact name, court's own state, then owner or registry | Iowa registry 42 of 106 (39.6%); Polk IA owners 7 of 106 (6.6%); Lucas OH owners 10 of 1,265 (0.8%) | Registry 6.5% vs 39.6%; Polk 0.36% vs 6.6% (at most 5.5%); Lucas 0.39% vs 0.8% (up to half) | 23,258 company judgments since 2016-12-11 | Small fix, then medium |
| 3 | Court office or case-number digit to a set of counties | 94.0% of 12,140 held-out debtors live in a county already seen for that office | 62.3% for other offices of the same court | Narrows every federal case; median 8.5 counties, not 20 | Medium: about 580 codes |
| 4 | One debtor, same county, same middle initial | Newton tax liens 68 of 605 (11.2%); Lucas bankruptcies with a rare name 18 of 632 (2.8%) | 7%; 5% (Polk IA 9%) | 36% to 58% of Newton's single debtors print an initial | Medium; stays "possible" |
| 5 | Lender + borrower on a county foreclosure notice | Westchester NY: 3 of 12 | 4 of 126 elsewhere (about 13%) | At least 28 US foreclosures sit in a county with a stored recorder index (264 of 288 indexes placed) | Not worth a project |
| 6 | Federal judgment recorded at the county | Newton GA 4 of 895; Gadsden FL 0 of 144 | 0.09% vs 0.45% (at most 20%) | A few per county | Not worth a project |

- Row 1: the PR 333 rule needs each owner on a separate row. In Lucas it matched **0 of 501** joint bankruptcies; comparing the couple's words with the one-line owner matched 11 — measured, t21.py. Polk, which has separate rows, matched 6 of 105 with the old rule, against 7 of 17,977 from other states.
- PR 333 tied 12,003 joint bankruptcies in 10 counties — quoted, PR 333 (PR 333). No co-debtor rule exists in `src/equity/matching/`.
- **Check against printed parcel numbers:** 4,547 Newton property-tax executions print one. The couples rule answered 533 and included the printed parcel on 508 (95.3%). One name alone: 2,779 of 2,845 (97.7%) — measured, t30.py. These debtors owed tax on that parcel, so the rates do not carry over to judgments.
- Row 5: matching on the debtor's full name found 0 of 31; 22 of the 31 captions print one word for the debtor — measured, t26.py, t28.py. Of 805 federal foreclosure judgments since 2016-12-11, 390 have the US as plaintiff.
- Row 6: PR 333 found 26 in Westchester NY and 0 in Warren OH — quoted (PR 333).

### Inferences
- Joint bankruptcies, estimated: one of 216 files holds 93,240 cases, 18,184 with two people. Scaled by file size, that is about 25 million cases and 4.9 million joint ones.
- Matches nationwide are probably in the low hundreds of thousands. Weak estimate: it scales PR 333's 12,003 by my assumption that those ten counties hold about 2% of the country.

### Gaps
- Each hit rate comes from one to three counties, and the bankruptcy tests from one file (docket year 2019). No match was read by hand.
- The Newton test found 0 of 444 Atlanta-court joint bankruptcies. Few of those filers would live in Newton, so this says little.

## 2. What the stored federal records hold

### Takeaway
Names and amounts are mostly there; addresses are not, except in the loan and agency files. In the civil file, the county is usually the **plaintiff's**.

### Cited Findings

| Source | Sample | Names | Address or county | Amount |
|---|---|---|---|---|
| `us.fjc.idb.direct.civil_judgments` | 125,696 judgments, 2005 to June 2026 | Cut at about 30 letters | County on 86%; no address | 94% (n=26,189), in $1,000s |
| `us.courtlistener.dockets` | 359,742 dockets | Full caption; first defendant only | None | None |
| `us.courtlistener.bankruptcy_dockets` | 93,240 cases (1 of 216 files) | 99.9% two or more words; 82% with a middle name or initial | None | None |
| Court feeds (`us.flsb.rss`, `us.cacd.rss`) | 64,237 entries | Caption | **0 street addresses**; the text is only a label, 37 characters on average | None |
| `us.sba.chargeoffs` | 35,250 loans (1 of 6 files) | Borrower and lender | Borrower street address 100% | 100% |
| `us.epa.echo.administrative_orders` | 41,305 addresses | Yes | Street address | Not checked |
| `us.epa.echo.judicial_cases` | 7,602 judgments | Yes | 8% of parties have an address | 70% |
| `us.dol.msha_assessed_penalties` | 37,796 penalties | Yes | None | 100% |
| `us.hud.fha_mf_active_loans` | 15,792 loans | Yes | Property address 99% | Not in the tables read |
| `us.usda.mfh_514_515_loans` | 14,528 addresses | Not read | Street on 82% | Not read |

- **Who the debtors are, since 2016-12-11** (n=36,319): companies 23,258 (64%), people with first and last name 5,438 (15%), one word only 7,623 (21%). Where the US is plaintiff, 2,043 of 3,101 (66%) are one word, even after adding the docket's name — measured, t10.py, t26.py.
- **The county field.** The form behind it says: "except U.S. plaintiff cases, enter the name of the county where the first listed plaintiff resides"; in US cases, the first defendant's; in land condemnation, "the location of the tract of land involved" — [civil cover sheet JS 44](https://www.uscourts.gov/sites/default/files/js_044_-_civil_cover_sheet_1.pdf).
- The data agrees: plaintiffs with 20+ cases in a court average 4.3 counties when they are not the US and 18 when they are — measured, t8.py.
- **The matcher reads it as the debtor's county.** Rule `org_name_county` compares it with the parcel's county (`src/equity/matching/resolve.py`, lines 946-950). Of 36,319 judgments since 2016-12-11, 33,218 (91%) have a plaintiff other than the US, so any county they show is the plaintiff's by the form's definition. In three counties, 30 company debtors from in-state courts matched an owner and only 8 passed that county test — measured, t24.py.
- **Bankruptcy case numbers carry the court division.** 78% print no office code, but the first digit works as one: all 11 Lucas matches start with 3, as do only 127 of the 501 cases — measured, t21.py. The file shows 208 court-and-digit groups in 78 courts, plus 55 printed offices in 18 courts.

### Inferences
- Dropping the county test alone would add chance matches. In Lucas, in-state companies matched at 0.79% against 0.39% from far states; Toledo-office cases matched at 2.1%. The fix is the court's division, not the whole state.
- SBA charge-offs are already read by every run, and PR 338 adds mine penalties and EPA orders to every run, so these need little new work.

### Gaps
- SEC tables, terminated HUD loans and `judgment_registrations` contents were not opened.
- HUD and USDA property addresses were not tested against parcels.

## 3. What is already built, and what it says is not possible

### Takeaway
PR 333 built and measured five keys on an open branch. Its couples key has run in ten counties, plus Westchester judgments.

### Cited Findings
- Court + case number: 363,292 of 430,845 judgments tied to a docket, 0.12% wrong. EIN inside a Texas taxpayer number: 34,929 companies, 0.4% — quoted, PR 333 (PR 333).
- Dropped: federal case numbers printed by counties (0 confirmed). Not built: surety on a licence bond, and creditors in someone else's bankruptcy, because neither is stored — quoted, `docs/federal_keys.md` and `docs/unusual_links.md` on `claude/sweet-sagan-tgmsto`.
- One name alone was about 68% wrong for bankruptcies — quoted, `docs/unusual_links.md`.
- PR 338 fixed the weekly job never downloading court cases — quoted, PR 338 (PR 338). PR 391 wires 68 county judgment indexes — quoted, PR 391 (PR 391).

### Inferences
- The build in section 5 overlaps PR 333 (`federal_keys.py`) and probably PR 384 ("Read co-owner ... names from stored raw strings", title only read). Settle who owns the owner-name reader first.

### Gaps
- PR 333's figures were not re-run here.

## 4. Labor-bound or blocked

### Takeaway
Couples, companies and court divisions need only work and stored files. Full names for surname-only debtors are blocked by the CourtListener limit.

### Cited Findings

| Item | Status | Why |
|---|---|---|
| Couples to co-owned parcels | Labor, plus storage reads | The three bankruptcy tables total 9.8 GB (measured listing); reading only the needed columns is less |
| Company debtors to owners | Labor | Registries are stored for CO, CT, DC, IA, NY, OR, PA and RI, plus Texas taxpayers: 7,377 of 20,835 company judgments since 2016-12-11, after dropping governments, banks and insurers by name (measured). Folders exist; completeness was checked only for Iowa's names, and it holds active companies only |
| Court division to counties | Labor | Can be learned from stored cases; no court site needed |
| 7,623 surname-only debtors | **Blocked** | First names are only in the docket's party list. At 125 requests a day, one per case, 61 days (estimated) |
| Property named in a federal suit | **Blocked** | Not in captions or feed labels; needs the documents (PACER) |
| Chapter, dismissal | **Blocked** | Not in the bulk file (`config/courts_federal/us.courtlistener.bankruptcy_dockets.yaml`) |

### Inferences
- A US-plaintiff debtor with a full name has a known county, but there are only 432 such people and 626 companies since 2016-12-11.

### Gaps
- Whether one CourtListener request returns a full party list was not checked, so 61 days is a floor.

## 5. The build this supports

### Takeaway
Run the two-person key in every county with an owner list, for bankruptcies and for recorded liens. It is labor-bound and splits cleanly, but the rule itself is short. Most of the effort is checking counties, so on its own it may not fill the window.

### Cited Findings
- 1,107 stored `*.parcels` sources, 31 of them statewide, and 288 recorder or clerk indexes — measured from the folder list. How many print owner names was not counted.

### Inferences
1. **Shared piece first:** one reader for one-line couples and the court-division table (320 civil offices, about 263 bankruptcy codes).
2. **One unit per owner list, one config file each:** read how it prints two people, set the rule, run three controls (swapped couples, other-state courts, another county's debtors), and read 50 matches by hand. Where a lien prints a parcel number, use it as the answer key.
3. **Grade as PR 333 does:** `likely` only at 50+ matches and 2% wrong or less. Single names stay `possible`.
4. **Do separately, now:** stop treating the plaintiff's county as the debtor's. It is a small change to a live rule.

### Gaps
- The full run reads several GB from billed storage, so it needs the owner's yes before the final step. Writing and testing the rules on samples does not.
