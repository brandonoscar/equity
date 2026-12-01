# Judgment lien law by state: what a records system must encode to know whether a judgment or lien reaches a debtor's real property (51 jurisdictions, as of 2026-12-01)

Not legal advice. Every row below is a proposal for the owner to confirm, in the same spirit as `config/sol_proposed.yaml`. Status marks: **V** means the cell was checked against official statute text, in this pass or in the 2026-11-25 pass recorded in `research_notes/Judgment equity data and tasks/debts_enforceability.md`. **U** means unverified: it comes from a 2020 law-firm chart, a commercial guide, or statute knowledge.

Source keys used in the tables. Each is cited inline once here and by key in table cells:
- **[WW]**: White and Williams LLP, "Judgment Lien Duration, Expiration, Renewal or Revival", rev. 2020-01-20. — [WW PDF](https://www.whiteandwilliams.com/assets/htmldocuments/Judgment%20Liens%20-%20Rev%201-20-20.PDF)
- **[DE-notes]**: the repo's 2026-11-25 statute-text pass, which carries per-state links to official code pages. — `research_notes/Judgment equity data and tasks/debts_enforceability.md` (Q4, Q5)
- **[NCLC]**: NCLC "No Fresh Start" 2025, Table 2 and state summaries (Jan 2026), as transcribed into `config/exemptions_proposed.yaml`. — [NCLC Table 2](https://www.nclc.org/wp-content/uploads/2025/12/2025.12_Report_No-Fresh-Start_Table-02.pdf); [NCLC state summaries](https://www.nclc.org/wp-content/uploads/2026/01/2025_Report_No-Fresh-Start_State-Summaries.pdf)
- **[ER]**: eRegister, "Mechanics Lien Deadlines by State: All 50 States", published 2026-10-03. It gives the headline deadline (the general contractor's, and the residential one where the deadline varies) with statute cites per state. It is a commercial guide, so treat it as U. DC is not covered. — [eRegister](https://eregister.com/guides/mechanics-lien-deadlines-by-state)
- **[JEB]**: Joint Editorial Board for Uniform Real Property Acts, "The Six-Month 'Limited Priority Lien' for Association Fees under UCIOA", 2013-06-01, footnote 2 (statute list). — [JEB report](https://www.caionline.org/getmedia/be39aa6f-1080-4cbc-a6ac-8e7b4f9f9c17/UCIOA_Lien_Priority_Report.pdf)

## Q1. Per state: how a money judgment becomes a lien on real property, how long it lasts, how it is renewed, and post-judgment interest

### Takeaway
Attachment falls into five types. In **D** states, docketing or entry by the court clerk creates the lien in that county. In **R** states, the creditor must record an abstract, certified copy, transcript or notice with the county or town recorder. **C** is Ohio's certificate filed with the common pleas clerk. **E** is Maine, where an execution must be recorded. **X** states (MA, NH, RI) have no general judgment lien, so the creditor must attach or levy. Durations run from 5 years (PA lien; KS, NE, OH, OK and WY dormancy) to 20 years (CT, NJ, ND post-2021). Several states now key the rule to the judgment's entry date (VA 2021, ND 2021, IL 2026, AZ 2013/2018, UT 2025), so one number per state is not enough.

### Cited Findings
Columns: **Lien by** (method and office); **Life / lien term / renewal**; **Interest** (post-judgment, U unless the row says V). Duration and method rows come from [WW] unless the Status column links primary text checked in [DE-notes].

| St | Lien by | Life / lien term / renewal | Interest | Status |
|---|---|---|---|---|
| AL | R: certificate of judgment recorded in county probate office (6-9-210/211) | Judgment 10 yrs; revivable, never after 20 (6-9-190/191) | 7.5% (8-8-10) | U [WW] |
| AK | R: certified copy/abstract in recording district (AS 09.30.010) | Recorded lien ≤10 yrs; writ after 5 yrs needs motion | floating, Fed discount +3 | U [WW] |
| AZ | R: certified copy **plus** information statement with county recorder; no lien without both (33-961, 33-967) | Entered on/after 2013-08-03: 10 yrs; renew by affidavit (12-1612) or action within 10 yrs | lesser of 10% or prime+1%, fixed; medical debt lesser of 1-yr CMT or 3% (V) | V [A.R.S. 12-1551](https://www.azleg.gov/ars/12/01551.htm), [33-961](https://www.azleg.gov/ars/33/00961.htm), [44-1201](https://www.azleg.gov/ars/44/01201.htm) |
| AR | D: automatic in county of circuit/federal court; other counties by filing (16-65-117) | Act within 10 yrs; revive by scire facias (16-65-501) | 10% cap | U [WW] |
| CA | R: abstract of judgment, county recorder (CCP 697.310); personal property via Secretary of State notice JL1 | 10 yrs from entry (683.020); renewal application (683.110), barred or limited for some medical and personal debt since 2023 | 10%; lower consumer rate under SB 1200 (rate unconfirmed) | U (leginfo blocked) |
| CO | R: transcript with county clerk and recorder (13-52-102) | Lien 6 yrs unless revived; judgment revivable within 20 | 8% or contract | U [WW] |
| CT | R: judgment lien certificate in **town** land records (52-380a); personal property via SOTS (52-355a) | Lien 20 yrs; foreclose to enforce | ≤10% discretionary | U [WW] |
| DE | D: entry on Superior Court docket, county (10 Del. C. 4702) | Lien 10 yrs from entry; extend by scire facias +10 (4711) | Fed discount +5% | V lien term [10 Del. C. 4711](https://delcode.delaware.gov/title10/c047/sc01/index.html) |
| DC | R: filed and recorded with Recorder of Deeds (15-102) | 12 yrs; revival +12 (15-101, 15-103) | 70% of 1-yr T-bill, or contract | V [15-101](https://code.dccouncil.gov/us/dc/council/code/sections/15-101), [15-102](https://code.dccouncil.gov/us/dc/council/code/sections/15-102) |
| FL | R: certified copy plus address affidavit in county Official Records (55.10); personal property via Dept. of State judgment lien certificate (55.202) | Lien 10 yrs; re-record extends, max 20 from entry (55.10, 55.081); action on judgment 20 yrs (95.11) | quarterly CFO rate (55.03) | U [WW] |
| GA | D/R: fi.fa. entered on clerk's General Execution Docket of each county (GSCCCA statewide index) (9-12-81/86) | Dormant 7 yrs after rendition unless renewal entries; revival (9-12-60, -61) | prime +3% (7-4-12) | U [Justia 9-12-61](https://law.justia.com/codes/georgia/title-9/chapter-12/article-3/section-9-12-61/) |
| HI | R: Bureau of Conveyances / Land Court (single statewide office) (HRS 636-3) | Presumed paid 10 yrs; extend by motion to 20 max (657-5) | 10% (478-3) | U [WW] |
| ID | R: transcript or abstract, county recorder; "from the time of such recording, and not before" (10-1110) | Lien 10 yrs from recording; renewal order +10, recorded (10-1111) | Treasury-based | V [10-1110](https://legislature.idaho.gov/statutesrules/idstat/Title10/T10CH11/SECT10-1110/) |
| IL | R: memorandum of judgment, county recorder (735 ILCS 5/12-101) | Lien 7 yrs from entry/revival; revive before 20. Consumer-debt judgments entered ≥2026-01-01: 15 yrs, no revival (P.A. 104-0120) | 9%; lower for small consumer debt | V for 2026 change [P.A. 104-0120](https://ilga.gov/documents/legislation/PublicActs/104/104-0120.htm) |
| IN | D: entry in circuit clerk's judgment docket, county (34-55-9-2) | Lien 10 yrs; presumed satisfied at 20 | ≤8% | U [WW] |
| IA | D: district/federal judgment is a lien in county; transcript elsewhere | Lien 10 yrs from judgment; judgment 20 yrs; homestead excluded (624.23) | Treasury-based | V [624.23](https://www.legis.iowa.gov/docs/code/624.23.pdf) |
| KS | D: county of rendition; relates back to petition filing, ≤4 months before judgment (60-2202) | Dormant after 5 yrs without renewal affidavit or execution; costs/restitution after 2015-07-01 never dormant (60-2403) | Fed discount +4% | V [60-2202](https://www.ksrevisor.gov/statutes/chapters/ch60/060_022_0002.html), [60-2403](https://www.ksrevisor.gov/statutes/chapters/ch60/060_024_0003.html) |
| KY | R: certified judgment lien notice, county clerk (KRS 426.720) | Action within 15 yrs of last execution (413.090) | 6% or contract | U [WW] |
| LA | R: certified judgment recorded in parish mortgage records = judicial mortgage (CC 3300) | Judgment 10 yrs; revive by motion +10 (CCP 2031, CC 3501) | annual commissioner rate | U [WW] |
| ME | E: execution or attested copy filed in registry of deeds within 3 yrs of issuance; SoS for personal property (14 MRSA 4651-A) | Lien duration not confirmed (repo draft says 20 yrs) | 1-yr T-bill +6% | V creation [4651-A](https://legislature.maine.gov/statutes/14/title14sec4651-A.html) |
| MD | D: indexed and recorded in circuit court of county; District Court judgments recorded there (CJP 11-402) | 12 yrs from entry/renewal; renew by notice. A rule allowing only one renewal is pending | 10%; 6% on rent | V lien [CJP 11-402](https://mgaleg.maryland.gov/mgawebsite/Laws/StatuteText?article=gcj&section=11-402) |
| MA | X: no general judgment lien; attachment or levy of execution recorded in registry of deeds | Presumed paid 20 yrs (c.260 § 20) | 12% | U |
| MI | R: notice of judgment lien, register of deeds (600.2803) | Judgment 10 yrs; lien 5 yrs from recording, re-record once ≥120 days before expiry (600.2809, 600.5809) | 1% + 5-yr T-note avg | V [600.2809](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2809) |
| MN | D: docketing, county; registered (Torrens) land only if also recorded (548.09) | 10 yrs after entry; no renewal except child support | court-admin annual rate; 10% over $50k | V [548.09](https://www.revisor.mn.gov/statutes/cite/548.09) |
| MS | D: enrolment on circuit clerk's judgment roll (11-7-191) | Action within 7 yrs (15-1-43); renewal | judge-set | U |
| MO | D: circuit/federal/appellate judgments are county liens; associate, small-claims and municipal divisions are not automatically (511.350) | Presumed paid 10 yrs after rendition or revival (516.350) | 9% non-tort; tort Fed-funds based (V) | V [511.350](https://revisor.mo.gov/main/OneSection.aspx?section=511.350), [516.350](https://revisor.mo.gov/main/OneSection.aspx?section=516.350) |
| MT | D: docketing, county; abstract elsewhere (25-9-301) | Action within 10 yrs (27-2-201) | prime +3% | U |
| NE | D: entry in district court, county; transcript elsewhere | Dormant if no execution in 5 yrs (25-1515); revive within 10 | T-bill based | V dormancy [25-1515](https://nebraskalegislature.gov/laws/statutes.php?statute=25-1515) |
| NV | R: transcript, abstract or certified copy with county recorder (NRS 17.150) | 6 yrs; renew by affidavit filed within 90 days before expiry, then record (17.214) | prime +2% | V [NRS ch. 17](https://www.leg.state.nv.us/NRS/NRS-017.html) |
| NH | X: attachment or levy recorded in registry of deeds (RSA 511) | Action within 20 yrs (508:5) | Treasury-based annual | U |
| NJ | D: docketed in Superior Court Civil Judgment and Order Docket = **statewide** lien ("J" number); Special Civil Part judgments must be docketed there (2A:16-1, -11) | 20 yrs (2A:14-5); revival by action | court-rule rate (R. 4:42-11) | U (secondary, see Q7) |
| NM | R: transcript with county clerk (39-1-6) | Lien ≤14 yrs | 8.75%; higher for tort | U |
| NY | D: docketed by county clerk; lower courts by transcript (CPLR 5018, 5203) | Lien 10 yrs, extend in last year (5014); presumed paid 20 (211) | 9%; 2% consumer debt (2022) | U (nysenate blocked) |
| NC | D: clerk indexes on county judgment docket; transcript elsewhere | Lien 10 yrs from entry in each docketed county; new action on judgment (1-234, 1-47) | 8% | V [1-234](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-234.html) |
| ND | D: judgment docket, county; transcript elsewhere; homestead excluded (28-20-13) | Docketed ≥2021-08-01: 20 yrs, no renewal, then cancelled. Earlier: 10, or 20 if renewed by affidavit (repealed 2031-08-01) | prime-based | V [ch. 28-20](https://ndlegis.gov/cencode/t28c20.pdf) |
| OH | C: certificate of judgment filed with the **common pleas clerk** of each county, not the recorder (2329.02) | Dormant after 5 yrs (non-state) unless execution, certificate, garnishment or aid; each act renews; revival (2329.07) | statutory annual rate | V [2329.02](https://codes.ohio.gov/ohio-revised-code/section-2329.02), [2329.07](https://codes.ohio.gov/ohio-revised-code/section-2329.07) |
| OK | R: statement of judgment filed with county clerk (12 O.S. 706) | Unenforceable if not executed or renewed in 5 yrs (12 O.S. 735) | prime +2% | U |
| OR | D/R: lien in county of entry if judgment so provides; lien record abstract elsewhere (ORS 18.150, 18.152) | Civil remedies 10 yrs; extend 10 by certificate (18.180, 18.182) | 9% | V expiry [ORS ch. 18](https://www.oregonlegislature.gov/bills_laws/ors/ors018.html) |
| PA | D: prothonotary's judgment index, county | Lien 5 yrs; revival by writ or agreement (Pa.R.C.P. 3025–3031.1) | 6% | U [WW] |
| RI | X: execution levied and recorded in town land evidence records | Lien discharged 20 yrs from judgment | 12% | U |
| SC | D: entry on book of abstracts of judgments, each county; not on exempt property (15-35-810) | 10 yrs from judgment; no renewal | prime +4% | V [ch. 15-35](https://www.scstatehouse.gov/code/t15c035.php) |
| SD | D: docketing with circuit clerk; not on homestead (15-16-7) | Lien 10 yrs; renewal +10 (15-16-35, U) | Category B rate | V lien [15-16-7](https://sdlegislature.gov/api/Statutes/15-16-7.html) |
| TN | R: certified copy with register of deeds (25-5-101) | Enforceable 10 yrs; renew by motion (28-3-110; Rule 69.04) | TDFI formula rate −2% | U |
| TX | R: abstract recorded and indexed by county clerk (Prop. Code 52.001) | Dormant if no writ in 10 yrs; revive within 2 yrs (CPRC 34.001, 31.006); abstract lien 10 yrs | OCCC monthly, 5% floor, 15% cap; 6.75% in 2026 (V) | V rate [OCCC history](https://occc.texas.gov/wp-content/uploads/2026/11/PostjudgmentInterestRate_History.pdf) |
| UT | R: since 2002-07-01, judgment or abstract with debtor info recorded with county recorder (78B-5-202) | 8 yrs; renewals of 8 yrs repeatable, keeping original date and priority (S.B. 326, 2025) | 1-yr T-bill +2% | V [S.B. 326](https://le.utah.gov/Session/2025/bills/enrolled/SB0326.pdf) |
| VT | R: certified copy in **town** land records (12 VSA 2901) | Lien 8 yrs; renewal within 8 gives new lien if recorded (2903, 506) | 12% | V [12 VSA 2903](https://legislature.vermont.gov/statutes/section/12/113/02903) |
| VA | D: judgment lien docket of the circuit clerk where the land lies (county or independent city) (8.01-458) | Dated ≥2021-07-01: 10 yrs (child support 20), +10 by recorded certificate, once more +10 (max 30); earlier 20 (8.01-251) | 6%, or contract if higher (V) | V [8.01-251](https://law.lis.virginia.gov/vacode/title8.01/chapter3/section8.01-251/), [8.01-458](https://law.lis.virginia.gov/vacode/title8.01/chapter17/section8.01-458/) |
| WA | D: superior court judgment is a lien from filing on the county clerk's execution docket; abstract elsewhere (4.56.190/.200) | 10 yrs from entry; extend +10 (6.17.020) | 12% default; consumer 9%; private student loans prime+2% (V) | V [4.56.190](https://app.leg.wa.gov/RCW/default.aspx?cite=4.56.190), [4.56.110](https://app.leg.wa.gov/RCW/default.aspx?cite=4.56.110) |
| WV | R: abstract docketed in county commission clerk's judgment lien docket (38-3-5/6) | Lien 10 yrs; renewable 10 (38-3-18) | Fed discount +2% | U |
| WI | D: docketing in circuit court, county; transcript elsewhere (806.15) | Lien 10 yrs from entry; execution up to 20 | prime +1% | U (host blocked) |
| WY | R: certified copy/transcript with county clerk (1-17-302) | Dormant if no execution in 5 yrs; revive within 10 | 10% or contract | U |

### Inferences
- A judgment from a court index is a lien only where the state is D, or C with the certificate in the data. In R, E and X states the repo needs the recorder (or registry) index to prove a lien exists, and the lien clock often starts at recording, not entry (ID, MI, NV, VT). Store `lien_perfected_on` separately from `entered_on`, as the prior notes recommend.
- Short-dormancy states (KS, NE, OH, OK, WY at 5 years; PA lien at 5 years; GA at 7) are where a "live judgment" flag from entry date alone will most often be wrong. Renewals are events on the court docket, so the system needs docket events, not just the judgment row.

### Gaps
- Primary text was not read in this pass for the U rows above. Hosts were blocked by Cloudflare or 403 (caionline, levelset, seyfarth, nolo); leginfo, nysenate and Wisconsin were blocked earlier.
- 2026 values for floating interest rates (MI, MN, IA, NE, KS, ID, UT, GA, SC, NV, DE, WV, TN, ND, OK, OH, NJ, FL) were not collected. Only TX is confirmed (6.75%).
- The CA SB 1200 consumer-debt interest rate, the Maryland one-renewal rule's adoption, and Maine's execution-lien duration remain unconfirmed.

## Q2. Homestead exemption amounts (2025–2026) and whether they stop a judgment lien from attaching or only bar a forced sale

### Takeaway
Dollar amounts are in `config/exemptions_proposed.yaml` (NCLC 2025 plus 2026 statute changes). The repo does **not** record the second dimension: whether the homestead blocks the lien itself or only the sale. In TX, FL, IA, SD, ND and SC the judgment lien does not attach to the homestead. In most other states the lien attaches and the exemption protects equity up to the cap at a forced sale. Oklahoma and Kansas are unclear. NJ and PA give no homestead protection against judgment creditors, and DE and MD give a wildcard only.

### Cited Findings
- **Lien does not attach (code L):**
  - **TX.** A judgment lien does not attach to a pre-existing homestead. It can attach once the property stops being a homestead, and a lien that attached before the homestead arose stays valid. — [LoneStarLandLaw](https://lonestarlandlaw.com/release-and-removal-of-liens-against-the-texas-homestead/); [In re Henderson, 155 B.R. 157](https://law.justia.com/cases/federal/district-courts/BR/155/157/1540994/)
  - **FL.** A recorded judgment never becomes a lien on a Florida homestead (Const. art. X § 4). — [Alper Law](https://articles.alperlaw.com/asset-protection/can-creditors-force-sale-of-your-home/) (secondary)
  - **IA.** Judgment liens do not attach to real estate occupied as a homestead, except as § 561.21 provides. — [Iowa Code 624.23](https://www.legis.iowa.gov/docs/code/624.23.pdf)
  - **SD.** The lien attaches on docketing "except on the homestead". — [SDCL 15-16-7](https://sdlegislature.gov/api/Statutes/15-16-7.html)
  - **ND.** The homestead is excluded from the docketed lien. — [NDCC ch. 28-20](https://ndlegis.gov/cencode/t28c20.pdf)
  - **SC.** The judgment is not a lien on exempt property. — [S.C. Code 15-35-810](https://www.scstatehouse.gov/code/t15c035.php)
- **Oklahoma conflict.** A 2026 collection guide quotes 12 O.S. 706(B)(2) as saying the lien attaches to real property including the homestead, with only the sale forbidden. A 1917 Oklahoma Supreme Court case held that a judgment lien cannot attach to a homestead. — [People Locator OK guide](https://peoplelocatorskiptracing.com/oklahoma-judgment-collection/); [Garrison v. Carl (1917)](https://law.justia.com/cases/oklahoma/supreme-court/1917/25233.html)
- **Kansas unclear.** The constitution exempts the homestead from forced sale, but one commentary says nothing in it stops a judgment lien from attaching. — [ABI Journal](https://www.abi.org/abi-journal/judgement-liens-homestead-exemptions-and-involuntary-bankruptcies-who-gets-what-after)
- **Amounts per state (single owner; from [NCLC] as transcribed in `config/exemptions_proposed.yaml`, 2026 changes noted there).** Effect is **L** (lien blocked, cited above), **S** (forced-sale exemption only: the default reading, U unless cited), **N** (none or wildcard only) or **?** (unclear).
  - AK $72,900 S
  - AL $18,800 S ($20,475 from 2027-04-01)
  - AR unlimited (acreage) S?
  - AZ $425,200 (base $400,000, CPI) S, see the Inference below
  - CA county-median formula, floor about $361k–$373k, cap about $722k–$746k (sources conflict) S
  - CO $250,000 ($350,000 if 60+ or disabled) S
  - CT $250,000 S
  - DC unlimited S?
  - DE $500 wildcard N
  - FL unlimited (acreage) L
  - GA $21,500 S
  - HI $30,000/$20,000 S
  - IA unlimited L
  - ID $175,000 S
  - IL $50,000 ($100,000 for 2+ owners) from 2026-01-01 S
  - IN $22,750 S
  - KS unlimited (acreage) ?
  - KY $5,000 S
  - LA $35,000 S
  - MA $125,000 automatic, $500,000 declared S
  - MD $6,000 wildcard N
  - ME $94,300/$188,550 (NCLC) vs $80,000/$160,000 (Alper) S
  - MI $3,500 S
  - MN $540,000 ($1,350,000 agricultural) from 2026-07-01 S?
  - MO $15,000 S
  - MS $75,000 S
  - MT about $425,829, declaration required S
  - NC $35,000 S
  - ND $150,000 L
  - NE $120,000 S
  - NH $400,000 from 2026-01-01 S
  - NJ none N
  - NM $150,000 S
  - NV $605,000, declaration required S
  - NY $204,825 down to $102,400 by county tier S
  - OH $182,625 S
  - OK unlimited (acreage) ?
  - OR $158,300 from 2026-07-01 S/L?, see the Inference below
  - PA none ($300 wildcard) N
  - RI $500,000 S
  - SC $80,125 from 2026-07-01 L
  - SD unlimited L
  - TN $35,000 S
  - TX unlimited (acreage) L
  - UT $53,700 S
  - VA $50,000 + $5,000, declaration S
  - VT $125,000 S
  - WA greater of $125,000 or county median S
  - WI $75,000 S
  - WV $5,000 S
  - WY $100,000 S
  - Source for all amounts: `config/exemptions_proposed.yaml`; [NCLC Table 2](https://www.nclc.org/wp-content/uploads/2025/12/2025.12_Report_No-Fresh-Start_Table-02.pdf)

### Inferences
- **Arizona and Oregon may belong in L.** From statute knowledge (not fetched in this pass), A.R.S. § 33-964(B) says a recorded judgment does not become a lien on homestead property, and ORS 18.395(1) exempts the homestead "from the lien of every judgment" up to the dollar amount. If confirmed, the repo should treat the capped amount as lien-free equity, not just sale-protected equity. Both are flagged U.
- **Minnesota and Arkansas** may also bar attachment (MN § 510.01 exempts the homestead from "attachment"). Flag ? until read.
- **What this means for the code.** In L states, debtor equity in an owner-occupied homestead is unreachable while the homestead status lasts, regardless of amount. In S states, reachable equity = value − senior liens − exemption cap. In N states, reachable equity = value − senior liens.

### Gaps
- The L/S split was confirmed from primary text only for IA, SD, ND and SC. TX and FL rest on case law and secondary sources. The rest are default readings.
- I found no 50-state compilation of "lien attaches vs forced-sale-only".

## Q3. State tax liens and warrants: attachment and duration

### Takeaway
No free 50-state chart was found. Where sourced, state tax liens attach when a warrant, certificate or notice is filed (with the county recorder or the court clerk) and last about 10 years. Some states allow one refiling (MO, OK, MA up to 20 years after assessment), and Georgia allows none. A state tax warrant docketed with the court clerk usually has the effect of a docketed judgment (NY, WA, FL), so the judgment-lien rules in Q1 often govern its life.

### Cited Findings
- **CA.** The sales and use tax statutory lien (§ 6757) continues for at least 10 years unless paid. A state tax lien lasts 10 years from creation unless released or discharged. — [CDTFA annotation 170.0200](https://cdtfa.ca.gov/lawguides/vol2/suta/170-0200.html); [CDTFA 170.0002.850](https://cdtfa.ca.gov/lawguides/annotations/170-0002-850.pdf)
- **GA.** The Department has 10 years from the recording date to collect, extendable in cases such as bankruptcy or a payment plan. A tax lien may not be renewed. — [GA DOR Lien FAQ](https://dor.georgia.gov/lien-faq)
- **IA.** The lien attaches when the tax is due and payable and continues for 10 years. — [Iowa Code 422.26](https://www.legis.iowa.gov/docs/code/422.26.pdf)
- **MO.** A certificate of lien filed with the recorder expires 10 years after filing unless the Director refiles within that period. A refiled lien runs 10 years from refiling, and only one refiling is allowed. — [RSMo 143.902](https://revisor.mo.gov/main/OneSection.aspx?section=143.902)
- **MA.** The notice of tax lien may be refiled in the same office; a refiled lien ends no later than 20 years after assessment. — [830 CMR 62C.50.1](https://www.mass.gov/regulations/830-CMR-62c501-lien-on-property)
- **NY.** Tax Law § 174-a applies the civil judgment-lien rules to tax warrants. A Stewart title chart lists NYS tax warrants at 10 years. — [Tax Law 174-A](https://www.nysenate.gov/legislation/laws/TAX/174-A); [Stewart NYS & Federal Lien Chart](https://assets.stewart.com/content/dam/VU/PDFs/NYS%20%20and%20Federal%20Lien%20Chart.pdf)
- **OK.** A filed tax warrant lien lasts until released or at most 10 years from filing, and can be refiled once for another 10. — [OK title examination standard 25.6](https://www.courtrules.net/oklahoma/oklahoma-title-examination-standards/sec-25-6)
- **SC.** A Department of Revenue lien expires 10 years after filing with the clerk. — [SC DOR document](https://dc.statelibrary.sc.gov/server/api/core/bitstreams/d319182d-7f34-4ea8-a54a-4cb29b833f6e/content)
- **AL.** The lien lasts until paid, released or unenforceable through lapse of time; no fixed year count is given. — [ALDOR FAQ](https://www.revenue.alabama.gov/faqs/what-is-the-duration-of-a-tax-lien)
- **WA.** A tax warrant is filed with the superior court clerk. The DOR page gives no fixed lien term. — [WA DOR tax warrant](https://dor.wa.gov/education/audits/tax-warrant)
- **NJ (title chart, 2013).** Federal tax lien 10 years + 30 days from assessment; transfer inheritance tax lien 15 years; alcoholic beverage tax warrant 20 years. — [Stewart NJ Length of Lien Chart](https://www.stewart.com/content/dam/stewart/Microsites/new-jersey/pdfs/Length%20of%20Lien%20Chart%20111913-NEWEST%20(3).pdf)

### Inferences
- Default rule for an unconfirmed state: a state tax lien is a general lien from its filing date, with a 10-year life. Mark it `verified: false` and refuse to expire it without a confirmed rule, which matches the repo's refuse-on-null policy.
- Property (ad valorem) tax liens differ from state income or sales tax liens. They are generally first priority on the parcel regardless of recording date, which `config/rules.yaml` (recording_date only) does not capture.

### Gaps
- No sourced duration for the other 40 or so jurisdictions, including IL, OH, MI, PA, NJ (state taxes), TX, FL (warrant life), NC and VA.
- Federal tax lien rules (IRC 6321/6323/6502: 10 years from assessment, refiling) were not fetched from primary text in this pass.

## Q4. Mechanics lien deadlines: to record and to foreclose

### Takeaway
From [ER] (2026-10-03, statute cites per state), the headline deadline to record runs from 45 days (HI) to 200 days (RI), plus Texas's month-based rule. The deadline to foreclose runs from 90 days after recording (CA, MA) to 6 years (OH, SD). An unenforced mechanics lien lapses on its own, so the repo should expire mechanics liens at record date + enforcement window unless a lis pendens or foreclosure case appears.

### Cited Findings
All rows are from [ER] ([eRegister](https://eregister.com/guides/mechanics-lien-deadlines-by-state)), U. Format: record deadline / enforcement deadline. "LF" means last furnishing; "comp" means project completion; "rec" means recording. Where the deadline varies, it is the general contractor's and residential deadline.
- AL 6 mo after LF (varies by role) / "see statute" (35-11-221)
- AK 120 d after LF / 6 mo after rec
- AZ 120 d after comp / 6 mo after rec
- AR 120 d after LF / 15 mo after rec
- CA 90 d after comp / 90 d after rec
- CO 4 mo after LF / 6 mo after LF
- CT 90 d after LF / 1 yr after rec
- DE 6 mo after comp (filed in court by attorney) / see statute
- FL 90 d after LF / 1 yr after rec
- GA 90 d after LF / 365 d after rec
- HI 45 d after comp (court filing) / see statute
- ID 90 d after LF / 6 mo after rec
- IL 4 mo after comp / 2 yrs after comp
- IN 60 d after LF (residential) / 1 yr after rec
- IA 90 d after LF / 820 d after LF
- KS 4 mo after LF / 1 yr after rec
- KY 6 mo after LF / 1 yr after rec
- LA 60 d after comp / 1 yr after rec
- ME 90 d after LF / 120 d after LF
- MD 180 d after LF (court filing) / see statute
- MA 120 d after LF / 90 d after rec
- MI 90 d after LF / 1 yr after rec
- MN 120 d after LF / 1 yr after LF
- MS 90 d after LF / 180 d after rec
- MO 6 mo after LF / 6 mo after rec
- MT 90 d after LF / 2 yrs after rec
- NE 120 d after LF / 2 yrs after rec
- NV 90 d after LF / 6 mo after rec
- NH 120 d after LF / 120 d after LF (an attachment is needed to perfect)
- NJ 120 d after LF / 1 yr after LF
- NM 120 d after comp / 2 yrs after rec
- NY 4 mo after LF (single-family; 8 mo for other projects) / 1 yr after rec
- NC 120 d after LF / 180 d after LF
- ND 90 d after LF / 3 yrs after rec
- OH 60 d after LF (residential) / 6 yrs after rec
- OK 4 mo after LF / 1 yr after rec
- OR 75 d after LF or comp, whichever is earlier / 120 d after rec
- PA 6 mo after comp / 2 yrs after rec
- RI 200 d after LF / 40 d after the notice of intention is filed
- SC 90 d after LF / 6 mo after LF
- SD 120 d after LF / 6 yrs after LF
- TN 90 d after comp (or 10 d after a recorded notice of completion) / 1 yr after comp
- TX 15th day of the 3rd month after the month of completion (residential, varies by role) / 1 yr after the last day to file
- UT 180 d after comp / 180 d after rec
- VT 120 d after LF / 180 d after rec
- VA 90 d after the end of the month of LF (or comp, if earlier) / 6 mo after rec
- WA 90 d after LF / 8 mo after rec
- WV 100 d after LF / 6 mo after rec
- WI 6 mo after LF / 2 yrs after rec
- WY 150 d after comp / 180 d after rec
- **Source caveats.** A second search found other guides disagreeing on Texas and Pennsylvania figures and on trigger events. Deadlines differ by role in AL, CA, DE, KS, NM, OK, TX and WY, and by project type in IN, NJ, NY, OH and TN. — [ER](https://eregister.com/guides/mechanics-lien-deadlines-by-state); [Siteline](https://www.siteline.com/blog/mechanics-lien-rights-requirements-for-all-50-states); [Terrapin](https://terrapincg.com/news/mechanics-lien-timing-by-state-2026)

### Inferences
- For expiry, the repo needs the trigger date: recording (most states), last furnishing (CO, IA, ME, MN, NC, NH, NJ, SC, SD), or completion (IL, TN). Recorder indexes give only the recording date. In last-furnishing and completion states the conservative rule is to expire at the latest possible date, using the recording date as a lower bound for last furnishing, or to mark the lien unknown.
- In many states a mechanics lien's priority relates back to the visible start of work, not to its recording date. A recording-date-only priority rule will misorder these against mortgages recorded during construction. (Statute knowledge; not sourced in this pass.)

### Gaps
- **DC** is missing from [ER]. Statute knowledge says D.C. Code § 40-301.02 requires recording within 90 days after completion, with enforcement within 180 days (§ 40-303.03?), but this is unverified.
- Primary statute text was not read for any mechanics row. Levelset and Seyfarth charts were blocked (403/Cloudflare).

## Q5. Priority basics: first in time, purchase-money mortgages, tax super-priority, HOA super-priority

### Takeaway
The default ordering is first in time by recording or docketing date, which the repo already plans (`rules.yaml: priority.method: recording_date`). The main exceptions are property tax liens (generally first regardless of date), HOA/condo "limited priority" super-liens in about 22 jurisdictions, mechanics liens that relate back to the start of work, and purchase-money mortgages, which beat earlier judgment liens against the buyer.

### Cited Findings
- **HOA/condo limited-priority ("super lien") jurisdictions, per [JEB] footnote 2 (2013):**
  - Six months of assessments, from uniform acts:
    - AL (condo, 35-8A-316(b))
    - AK (34.08.470(b))
    - CO (38-33.3-316(b))
    - CT (47-258(b), plus costs and attorney fees)
    - DE (25 Del. C. 81-316(b))
    - MN (515B.3-116(c))
    - MO (condo, 448.3-116(2), limited to dues at refinancing)
    - PA (68 Pa.C.S. 3315, 4315, 5315)
    - RI (condo, 34-36.1-3.16(b))
    - VT (27A § 3-116(b))
    - WA (condo, 64.34.364(3))
    - WV (36B-3-116(b))
  - Nevada: nine months (NRS 116.3116(2)).
  - Non-uniform statutes:
    - DC (condo six months, D.C. Code 42-1903.13(a)(2))
    - FL (12 months or 1% of original mortgage debt, 718.116(1)(b), 720.3085(2)(c))
    - IL (condo six months, 765 ILCS 605/9(g)(4))
    - MD (HOA four months, RP 11B-117(c))
    - MA (condo six months, c.183A § 6(c))
    - NH (condo six months, 356-B:46(I))
    - NJ (condo six months, 46:8B-21)
    - TN (condo six months, 66-27-415(b))
  - KY, ME, NE, NM, NC, TX and VA adopted the Uniform Condominium Act **without** the priority. — [JEB](https://www.caionline.org/getmedia/be39aa6f-1080-4cbc-a6ac-8e7b4f9f9c17/UCIOA_Lien_Priority_Report.pdf)
- **Alaska.** The super-priority covers the most recent six months of delinquent assessments, and an HOA foreclosure of it eliminates the first mortgage. — [AHFC Super Liens](https://www.ahfc.us/application/files/7815/4664/5564/Super_Liens.pdf)
- **Nevada.** The Nevada Supreme Court held that an HOA's foreclosure of its super-priority portion extinguishes the first deed of trust. — [SFR Invs. Pool 1 v. U.S. Bank (2014)](https://law.justia.com/cases/nevada/supreme-court/2014/63078.html)
- **Connecticut conflict.** A state-by-state guide reports nine months after a 2013 amendment; [JEB] lists six. — [Chapman Law Review](https://digitalcommons.chapman.edu/cgi/viewcontent.cgi?article=1422&context=chapman-law-review) (via search summary); [JEB]
- **Washington.** One source says there is no six-month priority if the HOA forecloses non-judicially. — [Nolo HOA super liens](https://www.nolo.com/legal-encyclopedia/homeowners-association-super-liens.html) (search snippet)

### Inferences
- **Lien-stack rule to add.** In super-lien states, split an HOA lien into a priority slice (N months × the monthly assessment) ranked ahead of the first mortgage, with the remainder ranked by recording date. Florida's rule is a cap on what a foreclosing first mortgagee owes, not a true super-priority. Code it separately.
- **Purchase-money mortgage priority** over a prior general judgment lien against the purchaser, and property-tax first priority, are general rules (statute knowledge, e.g. Cal. Civ. Code 2898). They should be explicit config switches, not inferred from dates.
- **Renewal and priority.** Renewal of a judgment can keep or lose the original priority: Utah keeps it (S.B. 326); Illinois, Colorado and Pennsylvania revival rules vary. `sol.yaml` already has the field `renewal_keeps_priority`.

### Gaps
- Changes after 2013 to the HOA list were not verified. These include Washington's WUCIOA (RCW 64.90.485, 2018), Oregon's conditional priority (ORS 94.709/100.450), Hawaii and Connecticut's nine-month claim. The CAI policy page was blocked by Cloudflare.
- No primary source was read for purchase-money priority or property-tax super-priority per state.

## Q6. Where satisfactions and releases appear (to mark a debt paid)

### Takeaway
Releases appear where the lien was created, and often in the court as well. In D states the satisfaction is entered on the court docket that is also the lien index. In R states the creditor must file a satisfaction with the court **and** record it with the recorder of every county where the abstract was recorded (CA explicitly; FL within 60 days). In Ohio it goes to the common pleas clerk; in X states, a discharge of attachment or execution goes to the registry. A court-only data source will therefore miss recorder-only releases, and a recorder-only source will miss docket-only satisfactions.

### Cited Findings
- **California.** On payment the creditor must immediately file an Acknowledgment of Satisfaction (EJ-100) with the court (CCP 724.030). If an abstract was recorded, the acknowledgment must list each county and its book and page, and it must be recorded with each of those county recorders to clear the lien (724.040, 724.060). The debtor may demand it if the creditor fails to file. — [CCP 724.040](https://california.public.law/codes/code_of_civil_procedure_section_724.040); [Sacramento Law Library](https://saclaw.org/resource_library/ej-satisfaction-of-judgment/); [Justia CCP 724.010–.100](https://law.justia.com/codes/california/2010/ccp/724.010-724.100.html)
- **Florida.** Within 60 days after full payment, the holder of a lien or judgment (or the attorney of record) must execute an acknowledged satisfaction and send it for recording in the county's official records. — [Fla. Stat. 701.04 (2025)](https://www.leg.state.fl.us/Statutes/index.cfm?App_mode=Display_Statute&URL=0700-0799%2F0701%2FSections%2F0701.04.html)
- **New Jersey.** A debtor may apply to cancel a docketed judgment one year or more after a bankruptcy discharge (N.J.S.A. 2A:16-49.1). Cancellation is on the Superior Court docket, not the recorder. — [Search summary of NJ courts opinions](https://njcourts.gov/system/files/court-opinions/2024/a1300-22.pdf)
- **Texas.** The search found no judgment-lien release deadline. A Texas homestead can be cleared by a debtor's homestead affidavit and release procedure. — [LoneStarLandLaw](https://lonestarlandlaw.com/release-and-removal-of-liens-against-the-texas-homestead/)
- **Release location by state (derived from the Q1 lien method):**
  - **Court docket only**, where the docket is the lien index: AR, DE, IN, IA, KS, MD, MN (plus the Torrens registrar), MS, MO, MT, NE, NJ, NY, NC, ND, PA, SC, SD, VA, WA, WI, and OR for the county of entry.
  - **Court plus each recording office**: AL (probate), AK, AZ, CA, CO, CT (town), DC, FL, HI (Bureau/Land Court), ID, IL, KY, LA (parish cancellation), MI, NV, NM, OK, TN, TX, UT, VT (town), WV (county clerk), WY.
  - **GED cancellation** entry: GA.
  - **Common pleas clerk** of each certificate county: OH.
  - **Registry of deeds** (discharge of attachment or execution): MA, ME, NH, RI (town).
  - Statute requirements are cited for CA and FL only; the rest is U.

### Inferences
- The `terminating_ref_types` in `config/doc_types.yaml` (`releases`, `satisfies_judgment`) assume a recorded instrument that references the lien. For D states the repo also needs to read **court docket satisfaction events** (for example "satisfied", "warrant of satisfaction", "cancelled") as terminators, keyed by case number.
- Treat a lien as open only if no terminator appears in **either** index. A missing satisfaction is weak evidence of non-payment, because creditors often fail to file. California and Florida impose duties and penalties, but compliance is imperfect.

### Gaps
- Satisfaction filing deadlines and penalties were confirmed only for CA (immediately) and FL (60 days). Other states were not checked.

## Q7. Which states have statewide judgment lien filings and which are county by county?

### Takeaway
For real property, only New Jersey docketing creates a true statewide judgment lien. Hawaii (one statewide Bureau of Conveyances and Land Court) and DC are single-office jurisdictions. Everywhere else the lien is per county, or per **town** (CT, VT, RI). Secretary of State filings reach **personal property** only (CA, CT, ME, FL), not land.

### Cited Findings
- **NJ.** "A holder of a docketed judgment has a lien on all real property held by the judgment debtor in the state" (N.J.S.A. 2A:16-1, 2A:17-17). Special Civil Part judgments become statewide liens when docketed with the Superior Court Clerk ("J" docket number). A 2023 Stewart memo puts the duration at 20 years (2A:14-5). — [NJ App. Div. A-1300-22 (2024)](https://njcourts.gov/system/files/court-opinions/2024/a1300-22.pdf); [NJ App. Div. 2005](https://law.justia.com/cases/new-jersey/appellate-division-published/2005/a2116-04-opn.html); [Stewart NJ judgment memo](https://www.stewart.com/content/dam/stewart/Microsites/new-jersey/pdfs/n2k-judgment-may-9-2023.pdf)
- **Personal property via the Secretary of State:**
  - **CA.** A notice of judgment lien (JL1) filed with the SoS covers accounts, equipment, inventory and similar property. — [CA SoS Judgment Lien](https://www.sos.ca.gov/business-programs/ucc/judgment-lien)
  - **CT.** A judgment lien certificate filed with the SOTS reaches non-exempt personal property. — [CGS 52-355a (Justia)](https://law.justia.com/codes/connecticut/2011/title52/chap906/Sec52-355a.html)
  - **ME.** Filing an execution with the SoS creates a personal-property lien if done within 3 years of issuance. — [14 MRSA 4651-A](https://www.legislature.maine.gov/legis/statutes/14/title14sec4651-A.html)
  - **FL.** The Department of State keeps judgment lien certificates (1999 bill text, possibly outdated). — [FL 1999 HB 2041](https://flsenate.gov/Session/Bill/1999/2041/BillText/Filed/HTML)
- **County-by-county.** Every other D state needs a transcript or abstract docketed in each other county (AR, IA, MN, MO, MT, NC, NE, ND, NY, SC, WA, WI). Every R state needs a recording in each county or town (AZ: "in each county where the judgment creditor desires the judgment to become a lien"). — [A.R.S. 33-961](https://www.azleg.gov/ars/33/00961.htm); [G.S. 1-234](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-234.html)
- **Georgia.** The GSCCCA keeps a statewide index of General Execution Docket entries. The lien itself runs in each county where the fi.fa. is entered. — `config/sol_proposed.yaml` (U); [Justia 9-12-61](https://law.justia.com/codes/georgia/title-9/chapter-12/article-3/section-9-12-61/)

### Inferences
- The schema needs a lien **scope** field: `statewide` (NJ, plus HI and DC as single offices), `county`, `town` (CT, VT, RI land records), or `registry district` (MA and ME). A county-scoped lien reaches only parcels in counties where it was docketed or recorded.
- The repo's `ct.sots.liens` source (in `config/debt_kinds.yaml`) is a personal-property filing. It should **not** count as a lien on Connecticut real estate; that needs the town clerk's judgment lien certificate.

### Gaps
- Hawaii's single-office status and the NJ statute text were not read from primary sources in this pass.

## Q8. What `config/sol.yaml`, `sol_proposed.yaml`, `exemptions_proposed.yaml` and `rules.yaml` already encode, and what is missing or unverified

### Takeaway
`sol.yaml` (the only table code reads) is entirely null for all 51 jurisdictions by design: the owner fills it. `sol_proposed.yaml` holds a draft for all 51, with 18 rows statute-checked. `exemptions_proposed.yaml` holds homestead amounts and tenancy-by-entirety for all 51. `rules.yaml` has only a recording-date priority method. Missing: tax-lien and mechanics-lien expiry, HOA super-priority, homestead lien-blocking, lien scope, docket-based releases and dated rules.

### Cited Findings
- **`config/sol.yaml`.**
  - Schema 1. For each of the 51 jurisdictions, `judgment_enforceable_years`, `lien_years`, `renewable`, `renewal_years`, `renewal_keeps_priority`, `statute` and `confirmed_by` are all `null`.
  - Code refuses to run a rule for a null state.
  - It cannot express entry-date or debt-type rules (VA, ND, IL, AZ, UT); `docs/sol_schema_proposal.md` proposes schema 2 with ordered `rules` and lien codes D/R/C/E/X.
  - Source: repo files `config/sol.yaml` and `docs/sol_schema_proposal.md`.
- **`config/sol_proposed.yaml`** (2026-11-23, `verified: false` everywhere).
  - It has `lien_created_by`, `lien_instrument`, `duration_and_renewal`, `homestead` and `post_judgment_interest` for 51 rows.
  - 18 rows carry `statute_text_checked: 2026-11-25`: AZ, GA, IL, KS, MI, MN, MO, MT, NV, NH, NC, ND, OH, OR, SC, UT, VA, WA.
  - The rest come from the 2020 White and Williams chart and statute knowledge.
  - Source: repo file.
- **Inconsistencies found in this pass:**
  - **MA homestead.** `sol_proposed` says "$1,000,000 (declared)"; `exemptions_proposed` says $125,000 automatic / $500,000 declared. — repo files
  - **ME.** `sol_proposed` codes the lien as "R", but the schema proposal and 14 MRSA 4651-A make it "E" (an execution must be recorded). The homestead is $188,550 in `sol_proposed` and in conflict in `exemptions_proposed`. — [4651-A](https://legislature.maine.gov/statutes/14/title14sec4651-A.html)
  - **OH.** `sol_proposed` still says "R/D". Statute text supports "C" (common pleas clerk). — [R.C. 2329.02](https://codes.ohio.gov/ohio-revised-code/section-2329.02)
  - **NJ.** Coded "D", but the lien is statewide; there is no scope field. — see Q7
  - **CT.** The lien is on town land records, but the repo's CT source is the SOTS (personal property). — see Q7
- **`config/exemptions_proposed.yaml`** (2026-11-26).
  - It has `kind`, `cap_usd`, `acreage_notes`, `declaration_required` (most `false` values marked UNVERIFIED), `tenancy_by_entirety` and `statute`.
  - It has **no field for whether the homestead blocks the judgment lien** (Q2).
  - Formula or conflict states: CA, ME, NY, WA.
  - Source: repo file.
- **`config/rules.yaml`.**
  - `priority.method: recording_date`; `same_day_tiebreak: null`.
  - Matching and transfer thresholds are null.
  - The WV assessed-ratio is null.
  - There are no rules for super-priority, relation-back, purchase-money priority or lien expiry.
  - Source: repo file.
- **`config/doc_types.yaml`.**
  - It lists MECHANICS_LIEN, TAX_LIEN_STATE, TAX_LIEN_FEDERAL, STATUTORY_LIEN and JUDGMENT_LIEN/ABSTRACT_OF_JUDGMENT.
  - Terminators are recorded `releases` and `satisfies_judgment` only.
  - There is no HOA_LIEN type and no expiry config.
  - Source: repo file.

### Inferences
Proposed additions, each as a proposal for the owner:
1. Adopt the schema 2 rules list, plus **`lien_scope`** (statewide/county/town/registry) and **`homestead_blocks_lien`** (true for TX, FL, IA, SD, ND, SC; to confirm for AZ, OR, MN, OK, KS, AR).
2. A new **`liens_expiry.yaml`** with:
   - mechanics-lien enforcement windows per state (Q4 table), with the trigger: recording, last furnishing or completion;
   - state tax-lien duration and refiling (Q3; null where unsourced);
   - federal tax lien at 10 years from assessment plus refiling.
3. **`rules.yaml` priority** switches: property-tax first; HOA super-priority months per state (Q5); mechanics-lien relation-back (on/off per state); purchase-money mortgage beats prior general liens against the buyer; same-day tiebreak.
4. **Release ingestion**: treat court-docket satisfaction events as `satisfies_judgment` terminators in D and C states. In R states require either a docket satisfaction or a recorded release, and record which was seen.
5. **Fix the five inconsistencies** above before the owner reviews `sol_proposed.yaml`.

### Gaps
- About 26 of 51 rows in the Q1 table remain U (no primary text read; TX is verified for interest only). The rows most worth checking next, by match volume per the schema doc, are NY, PA, CT, CA, TX and FL.
- State tax-lien durations are unsourced for about 40 states, and DC mechanics-lien deadlines are unsourced.
- The HOA super-priority list dates from 2013 and has not been checked against 2014–2026 amendments.
