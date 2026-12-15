# State rule tables: Plains states (IA, KS, MN, NE, ND, SD)

Research notes for the draft fragments of the state judgment-enforcement rule table (26 rule keys per state, drafts for the buyer's approval; every `approved_by` is null). All sources were accessed on 2026-12-05. Statute text was read on the official legislature site unless noted. Nebraska is the exception: see below.

Confidence counts per state (out of 26 rules):

| State | high | medium | low | null value |
|---|---|---|---|---|
| IA | 14 | 8 | 4 | 4 |
| KS | 15 | 6 | 5 | 5 |
| MN | 15 | 8 | 3 | 4 |
| NE | 8 | 12 | 6 | 6 |
| ND | 13 | 11 | 2 | 3 |
| SD | 14 | 9 | 3 | 4 |

Tenancy by the entirety, the creditor-of-one-spouse rule and community property were not re-researched in any state. They repeat `config/exemptions_proposed.yaml` ("None") or general knowledge, at medium confidence.

## Iowa (IA)

**Sources read** (Iowa Code 2026 chapter PDFs, legis.iowa.gov):
- [ch. 624](https://www.legis.iowa.gov/docs/code/624.pdf): 624.23 (10-year lien, homestead, bankruptcy discharge), 624.24 to 624.26 (docket and lien index; transcripts; federal judgments), 624.37.
- [ch. 614](https://www.legis.iowa.gov/docs/code/614.pdf): 614.1(6) (20 years), 614.2, 614.3 (9-year bar on an action on a judgment), 614.6, 614.9, 614.21 (ancient mortgages).
- [ch. 615](https://www.legis.iowa.gov/docs/code/615.pdf): 2-year limit on foreclosure-type judgments; 615.1A (assigned rent judgments).
- Interest: [535.3](https://www.legis.iowa.gov/docs/code/535.3.pdf) and [ch. 668](https://www.legis.iowa.gov/docs/code/668.pdf) (668.13).
- Homestead: [ch. 561](https://www.legis.iowa.gov/docs/code/561.pdf).
- Condominium lien: [ch. 499B](https://www.legis.iowa.gov/docs/code/499B.pdf).
- Mechanic's lien: [ch. 572](https://www.legis.iowa.gov/docs/code/572.pdf) (572.27, 572.28).
- Execution sales: [ch. 626](https://www.legis.iowa.gov/docs/code/626.pdf) (626.82 overplus, 626.88 deceased debtor).
- Tax sales: [ch. 446](https://www.legis.iowa.gov/docs/code/446.pdf) (446.16).
- Federal liens: [ch. 331](https://www.legis.iowa.gov/docs/code/331.pdf) (331.609).
- Municipal infractions: [ch. 364](https://www.legis.iowa.gov/docs/code/364.pdf) (364.22, 364.22B).
- Searched without a hit: chs. 447, 448, 504, 523I, 539, 557, 602, 627.

**Not reached:** nothing blocked. Not read: ch. 633 (probate claims), ch. 654 (whether 626.82 governs foreclosure special executions), Des Moines municipal code.

**Open questions for the buyer:**
- Does a judgment obtained in an action on an earlier judgment (614.3) keep the earlier lien's priority? The statute is silent.
- Iowa Code 331.609 requires notices of liens "for obligations payable to the United States" to be recorded with the county recorder. Does it also reach a federal money judgment in favor of the United States, alongside 624.23/624.24?
- Iowa tax sales sell a certificate for the amount due, so no sale surplus arises. No post-*Tyler* provision was found. Is any surplus right owed at the tax deed?
- 615.1A: an assigned rent judgment is void 2 years after entry. This matters for judgment buyers.

## Kansas (KS)

**Sources read** (ksrevisor.gov):
- Judgment liens: [60-2202](https://www.ksrevisor.gov/statutes/chapters/ch60/060_022_0002.html).
- Dormancy and revival: [60-2403](https://www.ksrevisor.gov/statutes/chapters/ch60/060_024_0003.html), [60-2404](https://www.ksrevisor.gov/statutes/chapters/ch60/060_024_0004.html).
- Assignment: [60-2405](https://www.ksrevisor.gov/statutes/chapters/ch60/060_024_0005.html).
- Interest: [16-204](https://www.ksrevisor.gov/statutes/chapters/ch16/016_002_0004.html).
- Homestead: [60-2301](https://www.ksrevisor.gov/statutes/chapters/ch60/060_023_0001.html), [60-2302](https://www.ksrevisor.gov/statutes/chapters/ch60/060_023_0002.html).
- Limitations: [60-511](https://www.ksrevisor.gov/statutes/chapters/ch60/060_005_0011.html), [60-515](https://www.ksrevisor.gov/statutes/chapters/ch60/060_005_0015.html), [60-517](https://www.ksrevisor.gov/statutes/chapters/ch60/060_005_0017.html).
- Mechanic's lien: [60-1105](https://www.ksrevisor.gov/statutes/chapters/ch60/060_011_0005.html).
- Execution sales: [60-2410](https://www.ksrevisor.gov/statutes/chapters/ch60/060_024_0010.html), [60-2414](https://www.ksrevisor.gov/statutes/chapters/ch60/060_024_0014.html), [60-2415](https://www.ksrevisor.gov/statutes/chapters/ch60/060_024_0015.html).
- Tax foreclosure: [79-2803](https://ksrevisor.gov/statutes/chapters/ch79/079_028_0003.html), [79-2804](https://www.ksrevisor.gov/statutes/chapters/ch79/079_028_0004.html).
- Condominium lien: [58-3123](https://ksrevisor.gov/statutes/chapters/ch58/058_031_0023.html).
- Probate: [59-2239](https://ksrevisor.gov/statutes/chapters/ch59/059_022_0039.html).

**Not reached:** several www.ksrevisor.gov section URLs returned an error page: 60-2304 (exemptions), 60-2401, 60-2402, 58-2312 (returned a different section), 79-2804a to 79-2804e. The general execution-sale surplus section was not located. Kansas AG Op. 1990-129 on 79-2803 was seen only in a search snippet. Not researched: old-mortgage expiry, religious corporations (ch. 17 art. 17), Wichita administrative judgments.

**Open questions for the buyer:**
- 16-204(e)(1): the rate "shall change effective July 1 of each year for both judgments rendered prior to such July 1 and judgments rendered during the twelve-month period". Does the rate float on old judgments?
- How does "county in which judgment is rendered" apply to a federal judgment (60-2202(a))?
- Does a revived judgment's lien keep its rank against liens that attached during dormancy?
- Does 60-517 (absence) affect dormancy?
- Who is "the owner or party entitled" to tax-foreclosure excess (79-2803)? No deadline is stated.

## Minnesota (MN)

**Sources read** (revisor.mn.gov):
- Judgment liens and assignment: [548.09](https://www.revisor.mn.gov/statutes/cite/548.09), [548.11](https://www.revisor.mn.gov/statutes/cite/548.11) (federal judgments), [548.12](https://www.revisor.mn.gov/statutes/cite/548.12), [548.13 via ch. 548 full](https://www.revisor.mn.gov/statutes/cite/548/full) (assignment), 548.14, 548.15, 548.101.
- Enforcement: [550.01](https://www.revisor.mn.gov/statutes/cite/550.01), [550.06 via ch. 550 full](https://www.revisor.mn.gov/statutes/cite/550/full), [550.37](https://www.revisor.mn.gov/statutes/cite/550.37) (pew and burial lot).
- Limitations: [541.03](https://www.revisor.mn.gov/statutes/cite/541.03), [541.04](https://www.revisor.mn.gov/statutes/cite/541.04), 541.05, [541.13](https://www.revisor.mn.gov/statutes/cite/541.13).
- Interest: [549.09](https://www.revisor.mn.gov/statutes/cite/549.09).
- Homestead: [510.01](https://www.revisor.mn.gov/statutes/cite/510.01), [510.02](https://www.revisor.mn.gov/statutes/cite/510.02), [510.07](https://www.revisor.mn.gov/statutes/cite/510.07).
- Common-interest assessment lien: [515B.3-116](https://www.revisor.mn.gov/statutes/cite/515B.3-116) (shows 2026 amendments).
- Mechanic's lien: [514.12](https://www.revisor.mn.gov/statutes/cite/514.12).
- Foreclosure surplus: [580.10](https://www.revisor.mn.gov/statutes/cite/580.10), 580.28.
- Tax-forfeit surplus: [282.005](https://www.revisor.mn.gov/statutes/cite/282.005).
- Federal liens: [272.479](https://www.revisor.mn.gov/statutes/cite/272.479), [272.481](https://www.revisor.mn.gov/statutes/cite/272.481).
- Religious corporations: 315.15, 315.42.
- 548.11 was located with a web search, then read on the revisor site.

**Not reached:** nothing blocked. Not read: 550.175 (homestead value over the cap), ch. 581 (foreclosure by action), ch. 524 (probate), ch. 315 in full, Minneapolis Code of Ordinances.

**Open questions for the buyer:**
- `sol_proposed.yaml` says "no renewal except child support". 541.04 allows an action on a judgment within 10 years. Should the table treat that as renewal, and does the new judgment keep priority?
- 510.02 now reads $540,000 / $1,350,000. `exemptions_proposed.yaml` says the statute "still shows $510,000", which is out of date. The amount matches.
- Which county is a federal judgment "docketed" in (548.11)?
- No bankruptcy or appeal tolling of the 10-year lien was found.

## Nebraska (NE)

**Official site blocked:** nebraskalegislature.gov reset every automated (curl) TLS connection. WebFetch reached it, but WebFetch returns only quote fragments under 125 characters. Chapter 25 was therefore read in full on the verbatim mirror rulesofcivilprocedure.com, which gives the statute text with its history line and a "Last verified July 22, 2026" stamp. The two 25-1504 sentences were also matched against the official page via WebFetch. Chapters 40, 45, 52, 76 and 77 are not on that mirror. Those rules rest on WebFetch fragments of the official page, so they are graded medium.

**Sources read** (mirror, ch. 25):
- Judgment liens: [25-1504](https://rulesofcivilprocedure.com/ne/chapter-25/section-1504/), [25-1303](https://rulesofcivilprocedure.com/ne/chapter-25/section-1303/), [25-1305](https://rulesofcivilprocedure.com/ne/chapter-25/section-1305/), 25-1306, [25-2721](https://rulesofcivilprocedure.com/ne/chapter-25/section-2721/).
- Dormancy, revival and lien preference: [25-1515](https://rulesofcivilprocedure.com/ne/chapter-25/section-1515/), [25-1420](https://rulesofcivilprocedure.com/ne/chapter-25/section-1420/), [25-1542](https://rulesofcivilprocedure.com/ne/chapter-25/section-1542/).
- Limitations: [25-202](https://rulesofcivilprocedure.com/ne/chapter-25/section-202/), 25-213, [25-214](https://rulesofcivilprocedure.com/ne/chapter-25/section-214/).
- Execution and exemptions: 25-1501, 25-1503, 25-1505 to 25-1507, 25-1513, 25-1514, 25-1516 to 25-1518, 25-1521, 25-1522, 25-1529, 25-1531, 25-1532, 25-1550, 25-1552.

**Sources read** (official, through WebFetch fragments):
- Interest: [45-103](https://nebraskalegislature.gov/laws/statutes.php?statute=45-103).
- Homestead: [40-101](https://nebraskalegislature.gov/laws/statutes.php?statute=40-101) (last amended 2024 LB1195).
- Condominium lien: [76-874](https://nebraskalegislature.gov/laws/statutes.php?statute=76-874).
- Construction lien: [52-140](https://nebraskalegislature.gov/laws/statutes.php?statute=52-140).
- Trust deed sale proceeds: [76-1011](https://nebraskalegislature.gov/laws/statutes.php?statute=76-1011).
- Tax deed surplus: [77-1838](https://nebraskalegislature.gov/laws/statutes.php?statute=77-1838) (history shows Laws 2026, LB1114).
- 25-1716 was also fetched; it turned out to cover unpaid court costs only.

**Not reached:** justia.com returned 403 and casetext returned 410 to direct reads, and nebraska.public.law did not respond. Not read: 40-102 to 40-116 (homestead selection), 45-103.01 to 45-103.04, ch. 30 (probate), judicial-foreclosure surplus, any statute on assigning a judgment (25-302 was seen only in search results), religious-corporation statutes, Omaha ordinances.

**Open questions for the buyer:**
- 25-1515 says the lien ceases if execution is not *sued out* within 5 years. 25-1542 says the lien loses preference against other good-faith creditors and purchasers unless execution is *taken out and levied* within 5 years. Which test controls for the table?
- Does the 25-1542 saving clause (appeal, injunction) also suspend dormancy under 25-1515?
- Is a homestead declaration needed? The answer is unverified. The table value is null.
- 77-1838: the grantee owes the surplus to the previous owner within 30 days. *Nieveen v. TAX 106* and *Fair v. Continental Resources* (Neb. 2024) were seen in search results only.

## North Dakota (ND)

**Sources read** (Century Code chapter PDFs, ndlegis.gov):
- Judgments: [ch. 28-20](https://ndlegis.gov/cencode/t28c20.pdf): 28-20-13, -14, -20, -21, -22, -23, -34, -35; 28-20-18 is repealed.
- Limitations: [ch. 28-01](https://ndlegis.gov/cencode/t28c01.pdf): 28-01-15, -26, -29, -32, -34.
- Exemptions: [ch. 28-22](https://ndlegis.gov/cencode/t28c22.pdf) (28-22-02).
- Homestead: [ch. 47-18](https://ndlegis.gov/cencode/t47c18.pdf).
- Condominium lien: [ch. 47-04.1](https://ndlegis.gov/cencode/t47c04-1.pdf) (47-04.1-11).
- Construction lien: [ch. 35-27](https://ndlegis.gov/cencode/t35c27.pdf) (35-27-25).
- Federal lien registration (UFLRA): [ch. 35-29](https://ndlegis.gov/cencode/t35c29.pdf).
- Foreclosure: [ch. 32-19](https://ndlegis.gov/cencode/t32c19.pdf) (32-19-06.1, -10, -11).
- Tax foreclosure: [ch. 57-28](https://ndlegis.gov/cencode/t57c28.pdf) (57-28-20).
- Nonprofit corporations: [ch. 10-33](https://ndlegis.gov/cencode/t10c33.pdf), searched only.

**Not reached:** t57c26.pdf does not exist (142 bytes). Not read: 28-23-09, title 30.1, ch. 47-19, Fargo ordinances.

**Open questions for the buyer:**
- 28-20-13 covers judgments docketed "before August 1, 2021" and those docketed "after August 1, 2021". A judgment docketed on that date itself falls under neither. 28-20-35 says "on or after".
- 28-20-34 sets a prime + 3 rate "in effect" each calendar year. Is it fixed at entry or floating?
- The 2026-11-25 notes flagged 28-20-34 as truncated. The full text shows that the 12% rate applied only through 2005.
- No current statute was found on docketing federal judgments: 28-20-18 was repealed in 1969, and ch. 35-29 covers only liens filed like tax liens.
- 57-28-20 names only the record owner as a claimant to tax-foreclosure excess; lienholders are not mentioned.

## South Dakota (SD)

**Sources read** (sdlegislature.gov API):
- Judgments: [ch. 15-16](https://sdlegislature.gov/api/Statutes/15-16.html) section list; 15-16-3, -5, -7, -9, -10, -11, -12, -28, -29, -30, -33, -34, -35, -36, -37, -39, -42.
- Limitations: [ch. 15-2](https://sdlegislature.gov/api/Statutes/15-2.html) section list; 15-2-5, -6, -7, -8, -20, -25, -28.
- Interest: 54-3-5.1, 54-3-16.
- Homestead: 43-31-1, -4, -6.
- Exemptions: 43-45-2, -3 (amended 2025).
- Mechanic's lien: 44-9-24, -26.
- Foreclosure: 21-47-18, -19; 21-48-16.
- Tax deed surplus: 10-25-39 (amended 2024 and 2025).
- Section lists only: chs. 43-15A and 55-17.

**Not reached:** nothing blocked. Not read: probate (title 29A), religious corporations (title 47), condominium assessment-lien rules (none in ch. 43-15A), Sioux Falls ordinances.

**Open questions for the buyer:**
- Is the $170,000 limit for owners 70 and older a cap on the creditor exemption? 43-45-3 (2025) says "The exemption is limited to one hundred seventy thousand dollars", while 43-31-1 uses $170,000 for the 70+ exemption from tax sale. `exemptions_proposed.yaml` reads it as a creditor cap.
- 15-16-33 allows renewal "prior to the expiration of ten years from the first docketing". Is a second renewal possible?
- Does a renewal keep the original priority (15-16-35 "continue")?
- 10-25-39 returns tax-deed surplus to the prior owner of record only.

## Across all six states

- `federal_judgment_lien`: IA (624.23 to 624.26), KS (60-2202(a)), MN (548.11), NE (25-1305) and SD (15-16-28, -29) have express statutes. ND repealed its statute in 1969. MN and ND UFLRA chapters cover only liens filed like tax liens, not money judgments. The IA (331.609) and KS UFLRA-type statutes were checked only for IA.
- `religious_property_enforcement`: no state has a NY RCL 12-style rule in the chapters searched. MN, ND and SD exempt pews and burial lots from execution. IA, KS and NE: "No statute found".
- `admin_judgment_assignment`: none found. Iowa 364.22B lets a city hire a private collection designee for delinquent municipal-infraction judgment debt; it does not allow sale. The other five states were not researched (null).
