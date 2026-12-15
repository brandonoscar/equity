# State rule tables: Central states (IL, MO, WI, KY, TN, OK)

Research notes for the draft fragments of the state judgment-enforcement rule table (26 rule keys per state, drafts for the buyer's approval; every `approved_by` is null). All sources were accessed on 2026-12-05. Every `quote` in the fragments was checked by script against the downloaded text it came from.

Confidence counts per state (out of 26 rules):

| State | high | medium | low | null value |
|---|---|---|---|---|
| IL | 18 | 7 | 1 | 1 |
| MO | 16 | 5 | 5 | 5 |
| WI | 0 | 23 | 3 | 3 |
| KY | 12 | 7 | 7 | 6 |
| TN | 0 | 17 | 9 | 5 |
| OK | 16 | 4 | 6 | 4 |

WI and TN have no high rules because their official statute sites could not be read; the text came from the lawserver.com mirror ("Current as of: 2024"). That is rated medium, as in the existing IN block.

Tenancy by the entirety, the creditor-of-one-spouse rule and community property were not re-researched through case law. Where no statute was read, they repeat `config/exemptions_proposed.yaml` or general knowledge.

## Illinois (IL)

**Sources read** (ILGA public file repository, ftp.ilga.gov; official):
- 735 ILCS 5:
  - [12-101](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K12-101.html): lien, 7 years, revival, foreclosure; also the version after P.A. 104-490.
  - [12-108](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K12-108.html), [12-109](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K12-109.html), [12-112](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K12-112.html).
  - [12-501](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K12-501.html), [12-502](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K12-502.html).
  - [12-901](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K12-901.html) to 12-903, 12-1001, 12-1006.
  - [2-1602](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K2-1602.html), [2-1303](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K2-1303.html), [2-403](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K2-403.html).
  - 13-116, 13-206, 13-208, 13-209, 13-215, 13-216, [13-218](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K13-218.html).
  - [15-1512](https://ftp.ilga.gov/ILCS/Ch%200735/Act%200005/073500050K15-1512.html).
- 765 ILCS:
  - [605/9](https://ftp.ilga.gov/ILCS/Ch%200765/Act%200605/076506050K9.html) (Condominium Property Act).
  - [1005/1c](https://ftp.ilga.gov/ILCS/Ch%200765/Act%201005/076510050K1c.html) (tenancy by the entirety).
- 770 ILCS:
  - [60/7](https://ftp.ilga.gov/ILCS/Ch%200770/Act%200060/077000600K7.html), [60/9](https://ftp.ilga.gov/ILCS/Ch%200770/Act%200060/077000600K9.html) (Mechanics Lien Act).
  - 110/1 to 110/5 (Uniform Federal Lien Registration Act).
- 65 ILCS 5/1-2.1-2, [1-2.1-8](https://ftp.ilga.gov/ILCS/Ch%200065/Act%200005/006500050K1-2.1-8.html), 1-2.2-55 (municipal administrative adjudication).
- 805 ILCS 110/35 to 110/51 (Religious Corporation Act).
- [P.A. 104-0553](https://ftp.ilga.gov/Public%20Acts/104/104-0553.htm) (tax deed surplus equity, new 35 ILCS 200/21-302).
- Chicago:
  - [Municipal Code 2-14-101 to 2-14-109](https://www.chicago.gov/city/en/depts/ah/supp_info/rules_and_ordinances/ordinance_/article_i_generalprovisions-sections2-14-101thru2-14-109.html) (DOAH; chicago.gov page).
  - [Administrative Debt Relief FAQ](https://www.chicago.gov/city/en/sites/administrative-debt-relief-program/home/faq.html).
  - [Law Dept. Collections](https://chicago.gov/city/en/depts/dol/supp_info/collections_and_ownershiplitigation.html).
- Secondary sources on the 2026 Chicago debt sale:
  - City Bureau, [debt guide](https://www.citybureau.org/newswire/debt-guide) (July 2026).
  - City Bureau, [tracking the debt sale](https://www.citybureau.org/notebook/tracking-chicagos-debt-sale) (July 29, 2026).
  - [Chicago Sun-Times, 2026-09-29](https://chicago.suntimes.com/city-hall/2026/09/29/city-council-raises-debt-threshold-marty-quinn-mayor-brandon-johnson). This turned out to be about the City's borrowing threshold, not the debt sale.

**Not reached:**
- ilga.gov: first a TLS error (the server sends no intermediate certificate). The Sectigo OV R40 intermediate was added to a local CA bundle; verification was not disabled. ilga.gov then returned 403 "Automated Request Blocked", and that page directs automated clients to ftp.ilga.gov, so ftp.ilga.gov was used with its 10-second crawl delay.
- Not found: the codified Chicago Municipal Code (American Legal), and any ordinance or contract authorizing the debt sale.

**Notable:**
- The judgment lien lasts 7 years. Revival is possible up to 20 years.
- Consumer debt judgments entered on or after 1-1-2026 cannot be revived but are enforceable for 15 years (2-1602(a-10)(3), P.A. 104-120).
- From 1-1-2027, judgments for unpaid medical debt cannot create a lien on the patient's primary residence (12-101 as amended by P.A. 104-490).
- 12-101 lets a recorded judgment lien be foreclosed like a mortgage, with a 6-month redemption period.

**Open questions for the buyer:**
- Does a revived judgment keep its original lien priority? 12-101 says it is a lien "from the time" the revival memorandum is recorded.
- What is the effective date of P.A. 104-0553? It "takes effect upon becoming law", but the approval date was not read. How does the surplus equity fund interact with liens?
- Does 13-216 (stay by statutory prohibition) extend the 7-year lien or the 20-year revival limit during a bankruptcy stay?
- Chicago DOAH:
  - 2-14-103 makes orders enforceable like judgments, and recorded orders liens enforceable like judgment liens.
  - The City is reported to be selling at least $1 billion of mostly vehicle-ticket debt to private collectors (2026 budget).
  - Does the sale include recorded DOAH judgments or liens on real property? Can a buyer enforce them under 12-101?
- Condominium 9(g)(4) is a post-sale duty of the purchaser to pay 6 months of assessments. Should it be coded as HOA superpriority?

## Missouri (MO)

**Sources read** (revisor.mo.gov OneSection pages; official; e.g. [511.350](https://revisor.mo.gov/main/OneSection.aspx?section=511.350)):
- Judgments and enforcement:
  - 511.010, 511.050, 511.350, 511.360, 511.370, 511.400, 511.440.
  - 511.690 to 511.720 (assignment).
  - 513.430, 513.440, [513.475](https://revisor.mo.gov/main/OneSection.aspx?section=513.475).
- Limitations: 516.103, 516.150, 516.200, 516.230, 516.240, [516.350](https://revisor.mo.gov/main/OneSection.aspx?section=516.350).
- Interest: 408.040.
- Mortgages and liens:
  - 442.020, 443.290, 443.300, 443.410.
  - [448.3-116](https://revisor.mo.gov/main/OneSection.aspx?section=448.3-116) (condominium lien).
  - 429.170 (mechanics' lien).
- Tax sale surplus: 140.230, 140.250.
- Cemeteries and religious corporations: 214.130, 214.190; chapters 214 and 352 by keyword.
- Municipal: 67.451, 71.285, 82.1025, 82.1027.

**Not reached:** nothing blocked. Not read: Supreme Court Rules 74.09 (revival) and 74.12 (assignment of judgments), Kansas City and St. Louis city codes, and Missouri case law on tenancy by the entirety.

**Open questions for the buyer:**
- **Homestead amount.** revisor.mo.gov now shows 513.475 at $40,000, "Effective - 01 Jan 2027" (A.L. 2026 H.B. 1870 merged with S.B. 835 & 1111). `exemptions_proposed.yaml` still says signing is not confirmed. The fragment keeps 15000 (today's amount) and records this in `disagreement`.
- Does a judgment revived by scire facias (511.370) keep its original lien priority?
- 516.200 (absence tolling) is annotated as unconstitutional as applied to defendants who leave the state (Bloomquist, Mo. banc 2008). Should it be treated as dead?
- Does 140.230 ("sold for taxes or other debt by the sheriff or collector") also govern surplus from sheriff's execution sales? No statute was found for surplus from deed-of-trust trustee sales.
- Municipal division judgments are not liens (511.350.3). No statute was found on selling administrative or municipal judgments.

## Wisconsin (WI)

**Sources read** (lawserver.com mirror, "Current as of: 2024"; e.g. [806.15](https://www.lawserver.com/law/state/wisconsin/wi-laws/wisconsin_laws_806-15)):
- Judgments: 806.12, 806.13, 806.15, 806.17, 806.18, 806.23, 806.24.
- Execution and exemptions: 815.04, 815.05, 815.18, 815.20, 815.21.
- Limitations: 893.19, 893.22, 893.23, 893.33, 893.40.
- Marital property and co-ownership: 700.18, 766.31, 766.55, 766.60.
- Liens: 703.165 (condominium), 779.06 (construction), 779.97 (UFLRA).
- Sales and surplus: 846.162, 75.36.
- Other: 157.11; chapter 187 index and 187.01.

**Not reached:** docs.legis.wisconsin.gov reset the connection for curl and returned 503 to WebFetch. Every Wisconsin rule is therefore at most medium. public.law and justia did not connect or returned 403. Milwaukee ordinances were not read.

**Notable:**
- The exempt homestead is excluded from the judgment lien itself (806.15(1); 815.20(1) "exempt ... from the lien of every judgment"). It is not merely exempt from sale.
- Wisconsin is a marital property (community property) state under ch. 766. `community_property` is set to true, with a note.
- No tenancy by the entirety.

**Open questions for the buyer:**
- The mirror is dated 2024. Re-check 75.36 (tax deed proceeds) for any later amendment before approval.
- Does a stay during appeal ("secured on appeal", 806.15(2)(b)) extend the 10-year lien, or only suspend it?
- Is a bankruptcy stay a delay "by law" under 806.15(2)(a)?
- How does 893.33 (30-year rule) apply to recorded mortgages?
- Does 806.18 assignment apply to municipal court judgments once they are docketed in circuit court (806.12(2))?

## Kentucky (KY)

**Sources read** (apps.legislature.ky.gov statute PDFs, statute.aspx?id=N; official):
- Judgment liens and execution:
  - [426.720](https://apps.legislature.ky.gov/law/statutes/statute.aspx?id=54153) (judgment lien, as amended 2023).
  - 426.035, 426.380, 426.500, 426.551, 426.555, 426.690, 426.955.
- Limitations: [413.090](https://apps.legislature.ky.gov/law/statutes/statute.aspx?id=43545), 413.100, 413.170, 413.180, 413.190, 413.260.
- Interest: [360.040](https://apps.legislature.ky.gov/law/statutes/statute.aspx?id=45719).
- Property and liens:
  - 381.050 (husband and wife conveyances).
  - 381.883 and 381.9193 (condominium liens).
  - 376.010, 376.090 (mechanics' liens).
  - 382.290, 382.360, 382.480 (federal liens).
- Homestead: 427.060, 427.100.
- Tax delinquency: 134.490, 134.546.
- Religious and charitable property: 273.100, 273.120, 273.140.
- Code enforcement: 65.8831, 65.8834, 65.8835, 65.8836.
- Louisville Community Progress code-lien memo (Nov 2025, PDF).

**Not reached:** nothing blocked. Not read: Louisville Metro ordinances, master commissioner sale and surplus rules, KRS 381.690 ff. (cemeteries).

**Notable:**
- Since 2023, a judgment lien expires 10 years after entry (426.720(2)(b)). It can be extended once, by up to 5 years, with a renewal notice filed at least 120 days before expiry.
- Liens created before 6-29-2023 end no later than 6-29-2033.
- `sol_proposed.yaml` gives only the 15-year action-on-judgment period, so a `disagreement` is recorded.
- Local code enforcement liens outrank all liens except taxes (65.8835), subject to the lienholder-notification system in 65.8836.

**Open questions for the buyer:**
- Is there any assignment-of-judgment statute or recording rule? None was found.
- Does 426.500 (execution-sale excess to the defendant) apply to certificate-of-delinquency foreclosure sales?
- KRS 381.050 allows survivorship only where it is expressly created. Confirm that this is treated as tenancy by the entirety, and the extent of the creditor-of-one-spouse rule ("Partial").

## Tennessee (TN)

**Sources read** (lawserver.com mirror, "Current as of: 2024"; e.g. [25-5-105](https://www.lawserver.com/law/state/tennessee/tn-code/tennessee_code_25-5-105)):
- Judgment liens: 25-5-101, 25-5-102, 25-5-105, 25-5-106, 25-5-107; title 25 chapters 2 and 5 indexes.
- Exemptions: 26-2-301, 26-2-302, 26-2-303, 26-2-305.
- Limitations and tolling: 28-1-109, 28-1-111, 28-1-112, 28-2-111, 28-3-110.
- Interest: 47-14-121, 47-14-122.
- Property: 36-3-505 (tenancy by the entirety); 35-17-102 (community property trusts); 35-5-116.
- Liens and surplus:
  - 66-27-415 (condominium lien).
  - 66-11-106 (mechanics' lien).
  - 66-21-201, 66-21-202 (federal liens).
  - 67-5-2702 (tax sale surplus).
- Municipal administrative hearings: 6-54-1004, 6-54-1009, 6-54-1013, 6-54-1016.
- Tenn. R. Civ. P. 69.04, on the [courtrules.net mirror](https://www.courtrules.net/tennessee/tennessee-rules-of-civil-procedure/rule-69-04).

**Not reached:**
- The official Tennessee Code (LexisNexis) needs JavaScript.
- tncourts.gov showed a JavaScript browser check.
- lawserver 66-5-105 returned 404.
- Not searched: Tennessee religious corporation statutes; Memphis and Nashville codes.

**Notable:**
- The lien lasts only the remainder of 10 years from judgment entry, not from registration (25-5-105).
- Rule 69.04 lets the judgment be extended for further 10-year periods by motion. No text read extends the lien with it.
- Condominium associations have a limited priority: 6 months of assessments, capped at 1% of the first mortgage's maximum principal. It is not transferable and ends if assigned (66-27-415(b)(2)(C)). This matters for anyone buying association liens.

**Open questions for the buyer:**
- After a Rule 69.04 extension, can the judgment be re-registered for a new lien, and with what priority?
- 25-5-106 (appeal) refers to "the time for sale" under 25-5-105, which now speaks of lien duration. How do they fit together?
- Is the bankruptcy automatic stay an "injunction" under 28-1-109?
- Is a federal court a "court of record" under 25-5-101(b)? No Tennessee statute on federal judgment liens was found.

## Oklahoma (OK)

**Sources read** (oklegislature.gov complete-title PDFs; official; PDFs generated 2026-11-05):
- [Title 12](https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os12.pdf):
  - 98 (absence tolling).
  - 706 (judgment lien), 727.1 (interest), 735 (dormancy), 759 (extending the lien), 773 (execution sale overplus).
  - 990.4 (stay pending appeal), 1081 (death of a party).
- [Title 31](https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os31.pdf): 1, 2, 5 (homestead).
- [Title 42](https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os42.pdf): 172 (mechanics' lien).
- [Title 46](https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os46.pdf): 301 (old mortgages).
- [Title 60](https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os60.pdf): 74 (tenancy by the entirety), 524 (Unit Ownership Estate Act).
- [Title 68](https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os68.pdf): 3131 (county resale surplus), 3402 and 3403 (UFLRA).
- Title 18: 562 to 564.3 (religious associations).
- Titles 11, 15 and 16: keyword searches.

**Not reached:** oscn.net shows a Cloudflare Turnstile challenge (not attempted). The OK City and Tulsa codes were not read. 11 O.S. 22-111 and 22-112 (municipal abatement liens) were not read for assignment terms.

**Notable:**
- The judgment lien attaches to the homestead, but the homestead is exempt from forced sale (706(B)(2)). This agrees with `sol_proposed.yaml`.
- A judgment goes dormant after 5 years without an execution, renewal notice, garnishment or income assignment (735).
- Mortgages cease to be liens 7 years after final maturity unless a Notice of Extension is recorded (46 O.S. 301(B)).
- County resale surplus: an assignment of the owner's right to excess proceeds made on or after the resale date is invalid (68 O.S. 3131).

**Open questions for the buyer:**
- 706 gives no lien term. The 5-year lien period is read from 735 and 759(C).
- Does an extended lien keep its original priority?
- Does a supersedeas stay (990.4) or a bankruptcy stay stop the 735 clock?
- Which federal judgments fall under the UFLRA (68 O.S. 3402) and which fall under 12 O.S. 706?
- `community_property` is false on general knowledge only (Oklahoma had an optional community property act that was later repealed; not verified).
- Does 12 O.S. 773 govern surplus from mortgage foreclosure sales?
