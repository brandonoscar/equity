# New rule keys (15 drafted states) and the LawAtlas debt-collection dataset

Researched 2026-12-05. All sources below were accessed 2026-12-05 unless a mirror's own date is given.
Drafts only: every rule has `approved_by: null`. Nothing here is applied.

Outputs (scratch, for merge into `config/state_rules_proposed.yaml` by the orchestrator):

- `/tmp/claude-0/-home-user-equity/f37f2be5-9448-52f2-9961-ecbb78a9dddb/scratchpad/sr/frag/new_<ST>.yaml` for
  FL OH LA NY NJ IN MI GA AL TX CA NC SC PA WV, each holding `federal_judgment_lien`,
  `religious_property_enforcement` and `admin_judgment_assignment`.
- `/tmp/claude-0/-home-user-equity/f37f2be5-9448-52f2-9961-ecbb78a9dddb/scratchpad/sr/frag/federal_new.yaml`
  (`federal_judgment_lien_28usc1962`).

All 16 files pass the brief's field rules (approved_by null; high needs cite + url + verbatim quote; null value has a note).

---

## Job 1: the three new keys

### Federal rule

- 28 U.S.C. 1962, read at https://www.law.cornell.edu/uscode/text/28/1962. A district-court judgment is a lien "in the
  same manner, to the same extent and under the same conditions as a judgment of a court of general jurisdiction in
  such State". The state's registration/recording/docketing steps apply **only if** state law lets federal judgments be
  registered the same way. Where no such state statute exists, the federal judgment is a lien from entry on the federal
  docket. In our 15 states that happens only in NJ (no statute found).
- Judgments **in favor of the United States** are excluded from 1962. 28 U.S.C. 3201, read at
  https://www.law.cornell.edu/uscode/text/28/3201, makes them liens on filing an abstract where a federal tax lien
  notice would be filed (26 U.S.C. 6323(f)): usually the office named in the state's Uniform Federal Lien Registration
  Act. The lien lasts 20 years and can be renewed once for 20 more with court approval. Florida's UFLRA (Fla. Stat.
  713.901) covers "other federal liens" filed like tax liens, so it reaches 3201 judgment liens. Other states' UFLRA
  adoptions were not checked.

### Per state: value, confidence and source

Confidence: H = high, M = medium, L = low; "null" means no value.

| St | federal_judgment_lien | religious_property_enforcement | admin_judgment_assignment |
|---|---|---|---|
| FL | H: FEFJA 55.502/55.503 (federal judgment is a "foreign judgment"; recorded with the circuit clerk) | L: no statute found | M: 162.09(3) fine lien runs to the local government; no assignment text |
| OH | H: ORC 2329.02 ("including district courts of the United States"; certificate filed with the common pleas clerk) | M: ORC 1721.07 cemetery lots exempt from execution; 2329.66(A)(8) burial lot | null |
| LA | H: R.S. 13:4204 (recorded in the parish mortgage records) | M: R.S. 8:313 cemetery property exempt from seizure; cannot be mortgaged | M: R.S. 13:2575(C) lien added to the ad valorem tax bill, then tax-sale law; no assignment text |
| NY | H: CPLR 5018(b) (transcript docketed by the county clerk) | H: RCL 12(1) + N-PCL 511 court or AG leave to sell or mortgage; CPLR 5206(f) burying ground | M: Charter 1049-a(d)(1)(g),(i) (judgment, $25k cap, 8 years); no assignment text |
| NJ | M: no state statute; D.N.J. applies 1962 directly (Conrail v. Alliance Shippers, 2015) | L: Title 16 trustee sale rules (snippets only) | null |
| IN | M: IC 34-55-9-2 ("whether state or federal"; lawserver 2024 mirror) | L: no statute found | null |
| MI | H: MCL 600.2801(a)(ii) (U.S. district or bankruptcy court judgment) | M: MCL 600.6023(1)(c) pew and burial rights exempt | M: MCL 117.4q(16), 117.4r (Detroit blight lien enforced by the city; no assignment text) |
| GA | M: OCGA 9-12-86(b) "or any federal court" + 9-12-84 (unofficial mirror) | L: no statute found | null |
| AL | M: Ala. Code 6-9-210 (certificate to the probate judge; lawserver 2024) | L: no statute found | null |
| TX | H: Prop. Code 52.007 (abstract recorded on the clerk's certificate) | M: Prop. Code 41.001(a) burial lots exempt | null (LGC 214.001 has no assignment text) |
| CA | H: CCP 697.060 (abstract recorded) | M: CCP 704.200 family and cemetery plots | null |
| NC | H: G.S. 1-237 (docketed on the superior court judgment docket) | M: G.S. 1C-1601(a)(1) burial plot | null |
| SC | H: S.C. Code 15-35-540 (transcript docketed with the common pleas clerk) | M: 15-41-30(A)(1) burial plot | null |
| PA | H: 42 Pa.C.S. 4305 (transcript filed with the prothonotary, except in the federal court's own county) | L: no statute found (42 Pa.C.S. 8124 read) | M: 53 P.S. 7147 (MCTLA sec. 33): municipal claims and judgments on them are assignable |
| WV | H: W. Va. Code 38-3-5 (county clerk dockets an authenticated abstract) | M: 35-1-9 / 35-1-11 trustee sales; members may petition the circuit court | null |

Count of non-null values: 15 federal (11 H, 4 M), 15 religious (1 H, 8 M, 6 L "No statute found"),
5 admin (5 M) + 10 null (L).

### Notable findings

- **NYC OATH/ECB (Charter 1049-a, read in OATH's PDF at https://www.nyc.gov/assets/oath/downloads/pdf/charter_1049a.pdf).**
  Under (d)(1)(g), a final civil-penalty order "shall constitute a judgment rendered by the board which may be entered in
  the civil court ... and may be enforced without court proceedings in the same manner as the enforcement of money
  judgments entered in civil actions". The cap is $25,000 per respondent. Under (i), the judgment stays in force for
  **eight years**, not the 20 years CPLR gives court judgments. Nothing in the section addresses assigning or selling
  these judgments. A web search found that DOF refers unpaid ECB judgments to contracted collection agencies and sells
  only property-tax liens, to a single authorized buyer (nyc.gov/liensale). No sale of ECB judgments was found.
- **NY Religious Corporations Law 12** (newyork.public.law mirror; official https://www.nysenate.gov/legislation/laws/RCO/12,
  updated Oct. 3, 2025). The corporation may not sell, mortgage or lease (over 5 years) its real property without court
  or AG leave under N-PCL 511/511-a. The text speaks to the corporation's own sale or mortgage. Whether an execution sale,
  or a foreclosure of a judgment lien, against religious-corporation land also needs leave is **not stated**. Case law
  was not read; this is open for the buyer.
- **Detroit (MCL 117.4q, 117.4r; official PDFs rendered Dec. 3, 2026).** A blight decision "may be enforced in the same
  manner as a judgment". The city may record it as a lien with the register of deeds. The lien is enforced by charter,
  like a delinquent-tax lien, or by ordinance; it lasts 10 years unless enforcement is begun; and it outranks most later
  liens. No statute text lets the city assign or sell it. The Detroit City Code (Department of Appeals and Hearings
  chapter) was not read.
- **Pennsylvania MCTLA sec. 33 (53 P.S. 7147; official PDF https://www.legis.state.pa.us/WU01/LI/LI/US/PDF/1923/0/0153..PDF).**
  "Any tax or municipal claim filed or to be filed ... and any judgment recovered thereon, may be assigned or transferred
  to a third party". This is the only express assignment authority found. Municipal claims include claims "for the
  removal of nuisances" and carry "penalties, interest, costs, fines". Open question: is a code-violation fine
  adjudicated by Philadelphia's administrative bodies itself a filable "municipal claim"?
- **Pennsylvania federal judgments.** Under 42 Pa.C.S. 4305(b), no prothonotary filing is needed in the county where the
  federal court sat. An E.D. Pa. judgment entered in Philadelphia therefore binds Philadelphia land with no state-docket
  entry. Our county judgment-index searches would miss it, so the federal docket must be searched too.
- **New Jersey.** No state statute for docketing federal judgments was found. By the 1962 rule, a D.N.J. judgment is a
  lien on NJ land without a Superior Court docket entry. The same search gap applies.
- **Louisiana R.S. 13:2575 (New Orleans).** Administrative-adjudication liens go on the ad valorem tax bill and fall under
  tax-sale law. A private party gets them only indirectly, through a tax sale.

### Sources read (Job 1)

Official legislature sites:
- FL: http://www.leg.state.fl.us/statutes/ (55.10, 55.502, 55.503, 162.09, 713.901)
- OH: https://codes.ohio.gov/ohio-revised-code/section-2329.02, -2329.66, -1721.07
- LA: https://legis.la.gov/legis/Law.aspx?d=77704 (13:4204), d=106372 (8:313), d=77362 (13:2575), d=77364 (13:2576)
- MI: https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2801, mcl-600-6023, and the
  https://legislature.mi.gov/documents/mcl/pdf/mcl-117-4q.pdf and mcl-117-4r.pdf PDFs
- NC: https://www.ncleg.gov/.../GS_1-237.html, GS_1C-1601.html
- SC: https://www.scstatehouse.gov/code/t15c035.php, t15c041.php
- PA: 42 Pa.C.S. 4305 and 8124 via the palegis.us PDF links in the YAML; MCTLA PDF above
- WV: https://code.wvlegislature.gov/38-3-5/, 35-1-9/, 35-1-11/
- NYC: OATH Charter 1049-a PDF

Verbatim mirrors:
- newyork.public.law: CPLR 5018, 5206; RCL 12; N-PCL 511
- california.public.law: CCP 697.060, 704.200; mirror verified Nov. 23, 2026
- texas.public.law: Prop. Code 52.007, 41.001; LGC 214.001
- lawserver.com: IN 34-55-9-2 and AL 6-9-210, "current as of 2024"
- rulesofcivilprocedure.com: GA 9-12-84, 9-12-86; currency not stated

Federal sources:
- law.cornell.edu: 28 U.S.C. 1962, 3201
- D.N.J. opinion: https://cases.justia.com/federal/district-courts/new-jersey/njdce/2:1993cv01327/86609/72/0.pdf

### Not reached or not researched

- justia.com returned 403 for GA, PA and NJ statutes, and codes.findlaw.com returned 403. GA, PA and NJ were therefore
  read on other mirrors or official PDFs. NJ Title 16 is known only from search snippets.
- These sites need JavaScript or blocked automated reads: official GA (LexisNexis), IN (iga.in.gov), AL, TX (the
  statutes.capitol.texas.gov chapter page) and nysenate.gov.
- The NYC Charter on amlegal.com returned 403. The OATH PDF was used instead; it is an undated reprint.
- `admin_judgment_assignment` was not researched beyond a web search for OH (Columbus/Cleveland), NJ (Newark),
  IN (Indianapolis), GA (Atlanta), AL (Birmingham), TX (Houston), CA (Los Angeles), NC (Charlotte), SC and WV.
  Those are null.
- `religious_property_enforcement` was a web search plus the general exemption statute only. Religious-corporation
  chapters were not read for FL 617, OH 1715, MI 458, GA 14-5, AL 10A-20, IN, NC 61, SC 33-31, PA 10 P.S. 81 /
  15 Pa.C.S. 5547 or TX. "No statute found" is therefore a low-confidence absence.

### Open questions for the buyer

1. NY: does RCL 12 / N-PCL 511 leave apply to a creditor's execution sale or lien foreclosure against
   religious-corporation land, or only to the corporation's own conveyances?
2. FL: for a Florida federal-district judgment, is recording a certified copy under 55.10 enough, or must it go through
   FEFJA 55.503/55.504?
3. NJ and PA: federal judgments can bind land with no county docket entry (NJ always; PA in the federal court's own
   county). Should the pipeline add a PACER judgment search for those cases?
4. PA: can Philadelphia administrative code-violation fines be filed as MCTLA "municipal claims", which would make them
   assignable under 53 P.S. 7147?
5. NYC: ECB judgments last 8 years under Charter 1049-a(d)(1)(i). Should they get their own enforceable-years row,
   separate from CPLR's 20 years?

---

## Job 2: LawAtlas debt-collection dataset

### Dataset found

The only LawAtlas dataset on this topic is **"State/Territory Debt Collection Litigation Laws"**. It was made by the
Temple University Center for Public Health Law Research with The Pew Charitable Trusts, and published Aug. 2, 2024.

- Page: https://lawatlas.org/datasets/debt-collection-litigation-laws
- Valid from Jan. 1, 2023, updated through Dec. 1, 2023; 56 jurisdictions.
- Earlier cross-sectional release (law as of Jan. 1, 2023, 51 jurisdictions):
  https://legacy.lawatlas.org/datasets/debt-collection-litigation-laws

There is no separate LawAtlas dataset for wage garnishment, judgment interest or exemptions. Those topics are questions
inside this one dataset (Q31-Q35). The only "related dataset" listed is about 340B hospital debt-collection policies,
which is not relevant.

### License: conflicting statements

Statement 1: the **current Terms of Use** (https://lawatlas.org/terms-of-use, section 3 "Rights") say NonCommercial:

> "Except as expressly otherwise noted, all data, codebooks and protocols you download from LawAtlas.org are made
> available to you in accordance with the Creative Commons Attribution- Noncommercial 3.0 Unported License (CC BY-NC 3.0)
> ... The CC BY-NC 3.0 License allows you to freely share and adapt LawAtlas.org content for any noncommercial purpose
> provided that you give appropriate credit, provide a link to the license, and indicate if changes were made. ...
> You may not use the material for commercial purposes."

Statement 2: the **"Data Licensing" link** in the current site footer goes to
https://monqcle.com/upload/5af45c46f5f53cb1018b4572/download. That file is the full **Creative Commons Attribution 4.0
International** legal code (5-page PDF).

Statement 3: the **legacy dataset page's download terms** ("Terms of Download, LAWATLAS DATA August 2015, Version 1.0")
say CC BY 4.0, commercial use allowed:

> "Except as expressly otherwise noted, all data, codebooks and protocols you download from LawAtlas are made available
> to you in accordance with the Creative Commons Attribution-4.0 International License
> (https://creativecommons.org/licenses/by/4.0/) ... The CC BY-4.0 License allows you to freely share and adapt
> LawAtlas.org content for any purpose, even commercial ones, provided that you give appropriate credit, provide a link to
> the license, and indicate if changes were made. ... Appropriate Credit means, if supplied, you must provide the name of
> the creator and attribution parties, a copyright notice, a license notice, and a disclaimer notice."

The dataset page itself states no license of its own.

**Attribution is required under either license.** The page supplies the citation to use: "Temple University Center
for Public Health Law Research (2024, August 2). State Debt Collection Litigation Laws. LawAtlas.org.
Lawatlas.org/datasets/debt-collection-litigation-laws". We would also need a license notice and an indication of changes.

**Redistribution:**
- CC BY 4.0 allows redistribution and commercial use, with attribution.
- CC BY-NC 3.0 allows non-commercial sharing and adapting only.

**Our use is commercial.** This repo finds reachable equity "behind our lien", so it serves a judgment-collection
business. Under the current Terms of Use (CC BY-NC 3.0), even internal use for that purpose is "commercial purposes"
and is forbidden. Under the legacy terms and the footer document (CC BY 4.0), it is allowed with attribution.

**Verdict: not clearly open for our use.** The binding, currently posted Terms of Use forbid commercial use. The CC BY 4.0
statements are older (2015 legacy terms) or are an unexplained footer link. Do not import until CPHLR confirms in
writing which license covers this dataset. Contact: lawatlas@temple.edu, or the dataset contact Katie Moran-McCabe,
kathleen.mccabe@temple.edu. Until then, the dataset can be used only as a pointer to statutes, which we then read and
cite ourselves. Facts and statute text are not the licensed material; the coded dataset is.

**Access:**
- The current site requires a free account to download data, codebook or protocol ("To download the Data, Protocol, or
  Codebook, we ask that you create a free account"). Our sourcing rules forbid logins, so nothing was downloaded there.
- The legacy page links the Jan. 2023 files directly on monqcle.com. I downloaded only the **codebook PDF**, to read its
  variable list. The data .xlsx was not downloaded.
- robots.txt on lawatlas.org disallows only /core/, /profiles/ and similar paths.

### Conditional import plan (only if CPHLR confirms CC BY 4.0)

**Files.** These are the Jan. 1, 2023 legacy release, file names from HTTP HEAD:
- Data: `Debt Collection Litigation Laws_Data 2.14.2024.xlsx`, https://monqcle.com/upload/65ccf9d99cd36090608b4585/download
- Codebook: https://monqcle.com/upload/65cc40079cd360714c8b4569/download
- Protocol: https://monqcle.com/upload/65cc40119cd360714c8b456a/download
- The current Dec. 1, 2023 release needs an account on lawatlas.org. Ask CPHLR for a direct link with the license
  answer.

**Format.** Excel, one row per jurisdiction (and per effective-date record in the longitudinal release). There are four
standard columns: jurisdiction, effective date, valid-through date, and legal text. The codebook says "LEGAL TEXT ... will
not download into Microsoft Excel". So the statute citation for each answer has to be taken from the web viewer
(citation titles such as "Ark. Code § 17-24-510" are embedded in the legacy page) or from the protocol.

**Questions (codebook, Jan. 2023).** Every answer is a 0/1 indicator variable named `DCL_*`.
- Q1-4: law type, policy type, debt types covered, court-type differences
- Q5-6: debt-claim statute of limitations (years) and tolling/revival
- Q7-9: court types, small-claims limits and restrictions
- Q10-22: venue, notice contents, service, response time and fees, ADR, default application
- Q23-27: evidence required for judgment, timing, sworn, reopening
- **Q28** `DCL_JudgmentSOL_{3..20 years | not specified}`: statute of limitations for enforcing the judgment
- **Q29** `DCL_JudgmentSOLExtension`: can it be extended
- Q30: attorney-fee caps
- **Q31** `DCL_PostJudgmentInterest_{2%..18% | floating | not specified}`: maximum annual post-judgment interest
- **Q32** `DCL_JudgmentEnforcement_{Wages, State income tax return, Real property, Personal property, Bank account,
  Investments, not specified}`
- Q33 exemption notice; Q34 how executions issue; Q35 garnishment notice

**Mapping to our rule keys** (the 23 in `rule_keys` plus the 3 new ones):

| LawAtlas variable(s) | Our key | Fit |
|---|---|---|
| Q28 `DCL_JudgmentSOL_*` | `judgment_enforceable_years` | Partial. Years only. No `runs_from`, no lien-vs-enforcement split, and coded from small-claims or limited-jurisdiction law where those differ (Q9). |
| Q29 `DCL_JudgmentSOLExtension` | `judgment_renewal` | Weak. Yes/no only: no method, no deadline. |
| Q31 `DCL_PostJudgmentInterest_*` | `judgment_interest_basis` | Partial. Gives a max rate or "floating" flag, not the basis or formula. |
| Q32(C) `..._Real property` | none (context for `judgment_lien_method`) | Says real property is reachable. Does not say how a lien arises. |
| Q5, Q6 debt SOL and tolling | none; would feed `config/sol_proposed.yaml` (debt SOL), not a rule key | Q5/Q6 cover debt-specific laws only. |
| Q33-Q35 exemption notice, execution, garnishment notice | none | No key. |
| Q1-Q4, Q7-Q27, Q30 litigation procedure and fees | none | No key. |

Our keys it **does not cover**: judgment_lien_method, judgment_lien_creation, judgment_lien_years,
renewal_keeps_priority, judgment_dormancy, all four tolling_* keys, old_mortgage_expiry, tenancy_by_entirety_exists,
tbe_creditor_of_one_spouse, community_property, homestead_exemption, homestead_declaration_required, hoa_superpriority,
mechanics_lien_enforcement_deadline, foreclosure_surplus, tax_sale_surplus, judgment_assignment,
federal_judgment_lien, religious_property_enforcement and admin_judgment_assignment. The dataset could fill at most 3 of
our 26 keys, and each only partly.

**Dates.** The dataset is law as of Jan. 1, 2023 (legacy) or Jan. 1 to Dec. 1, 2023 (current). Our `researched_on` is
2026-12-02, so the dataset is about 3 years staler than our drafts. Any value it supplies must be re-checked against the
current statute. Where it disagrees with a row researched on 2026-12-02, keep our row and record the LawAtlas value in
`disagreement`.

**Keeping imports as drafts.** Imported values would:
- go only into empty slots (value null), never overwriting a researched value;
- have `approved_by: null` and `confidence: medium`;
- have `cite` = "LawAtlas, State Debt Collection Litigation Laws (Temple CPHLR, 2024), Q<n>; <statute the dataset cites>";
- have `url` = the dataset page;
- have `quote` = null until someone reads the cited statute (so never high);
- have `note` stating the dataset's valid-through date and the CC BY 4.0 attribution and license notice.

`tests/test_state_rules_proposed.py` already fails on any non-null `approved_by`, so imported rows cannot be applied by
accident.

### Sources read (Job 2)

- https://lawatlas.org/terms-of-use
- https://lawatlas.org/datasets/debt-collection-litigation-laws
- https://legacy.lawatlas.org/datasets/debt-collection-litigation-laws (embedded download terms)
- https://monqcle.com/upload/5af45c46f5f53cb1018b4572/download ("Data Licensing" PDF, CC BY 4.0 legal code)
- Codebook PDF, https://monqcle.com/upload/65cc40079cd360714c8b4569/download, titled "Codebook for State Debt Collection
  Litigation Laws, January 2023"
- https://lawatlas.org/robots.txt
- https://lawatlas.org/datasets (the dataset index) returned 404.
