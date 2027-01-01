# Outside methods: linking recorded documents and court debts to parcels and people

Numbers are quoted from the linked page unless marked "computed here". "Excerpt only" means I saw the text in a search result and could not open the page. Nothing was measured on stored data. No county or court site was opened.

## 1. How do title plants and data vendors tie documents to parcels, and what do they say about labor and errors?

### Takeaway
The slow, people-bound step is the same everywhere: turning a legal description or a county's own parcel-number format into one property key, county by county. No vendor I found publishes a locate rate or error rate with a method behind it.

### Cited Findings
- To build a title plant, an entrant must "collect, compile, and index historical property records for each property"; the process is "time-consuming and expensive" — [FTC complaint, Fidelity/Stewart](https://www.ftc.gov/system/files/documents/cases/d09385_fidelity_stewart_administrative_complaint_public_version.pdf). An earlier complaint calls that time and expense a barrier to entry — [FTC, Fidelity/LPS](https://www.ftc.gov/es/system/files/documents/cases/140305fidelitcmpt.pdf)
- First American says that for decades capture meant "double-blind keying"; it holds over 8 billion document images — [Databricks customer story](https://www.databricks.com/customers/fadna)
- Its DataTrace unit ran 1,800+ title plants by April 2024, 1,100+ of them added since 2022, as part of an AI and automation program — [Inman](https://www.inman.com/2024/04/09/title-data-is-helping-real-estate-agents-and-lenders-prospect/)
- Researchers linking assessor files to parcel maps nationwide wrote text patterns **per county or town**, reformatted both numbers, repeated until unique matches peaked, then checked map distance to catch false links. This links "most parcel boundaries to assessment data in most counties" — [Nolte et al., Land Economics 2024](https://repository.library.noaa.gov/view/noaa/69519/noaa_69519_DS1.pdf)
- LightBox names its match steps: APN, modified APN, tax ID, address, special rules, owner name. A 100% match is "rare"; it cites a customer who reached 85% — [LightBox](https://lightbox.document360.io/docs/parcel-to-assessment-matching)
- The closest public analog to our job: a University of Washington team mapped old deeds to about 80,000 parcels from almost 15,000 documents. It took four years, "thousands of work hours" and 1,900+ volunteers (this includes searching about 7 million documents). They "often needed to go back and forth between old plat maps and current parcel maps" — [UW covenants project](https://depts.washington.edu/covenants/research.shtml)
- Minnesota's similar project says many covenants "will not automatically join to modern parcels" and gives manual clean-up steps — [Deed Machine docs](https://the-deed-machine.readthedocs.io/en/latest/modules/manual-data-cleaning.html)
- Title plants "often contain errors accumulated over many years", including legal descriptions missed when a document has several. No rate given — [ALTA news](https://alta.org/news-and-publications/news/20250902-HDEP-International-Launches-Title-Plant-Health-Check-Service)
- DataTrace (which sells title plants) says AI-only searches missed a meaningful matter in 40.8% of searchable files, from 200 random files — [Commercial Observer](https://commercialobserver.com/?p=576973)

### Inferences
- Two per-county tables are the labor: parcel-number format, and subdivision-name aliases. Both split cleanly by county and need reading, not new sources. This is the best outside match to "the only bottleneck is people".
- Split lots, metes and bounds and renamed plats will stay hard. Plan to leave them unlinked and counted.

### Gaps
- No published locate rate, documents-per-hour or cost-per-county figure found. ATTOM describes a 20-step process but no match percentage ([excerpt only](https://www.attomdata.com/data/property-data/recorder-data/)). Black Knight was not covered.

## 2. Which open rule sets and standards can be reused?

### Takeaway
One MIT-licensed rule set does what we need for lot and block. The best-known township/range parser is barred for commercial use. I found nothing open that turns metes and bounds into parcels.

### Cited Findings

| Resource | What it gives | License | Limits |
|---|---|---|---|
| Deed Machine [`parcel_utils.py`](https://raw.githubusercontent.com/UMNLibraries/racial_covenants_processor/main/apps/parcel/utils/parcel_utils.py) | Plain rules that build an "addition, block, lot" key: lot lists and ranges, number words, abbreviations. Also [alias tables](https://the-deed-machine.readthedocs.io/en/latest/modules/apps-plat-models.html) for plat and subdivision names | [MIT](https://raw.githubusercontent.com/UMNLibraries/racial_covenants_processor/main/LICENSE) | Partial lots return nothing |
| [pyTRS](https://www.github.com/JamesPImes/pyTRS) | Township, range, section, lots, quarter-quarters | [Non-commercial only; for-profit product work needs a paid license](https://raw.githubusercontent.com/JamesPImes/pyTRS/master/LICENSE.txt) | Author says proofread all results |
| [BLM national PLSS service](https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer?f=json) | Township, range, section and "intersected" polygons | Tagged public domain ([excerpt only](https://catalog.data.gov/dataset/blm-national-plss-public-land-survey-system-polygons-b9948); page gave a 404) | Survey grid, not subdivision lots |
| [PRIA document schema v2.4.1](https://www.commissions.leg.state.mn.us/inactive/erer/report/PRIA_DOCUMENT_v2_4_1.pdf) | Standard field names: parcel ID, plat name, subdivision, lot, block, section, quarter, township, range, abstract number; platted vs unplatted | Royalty-free, perpetual, derivatives allowed with a notice | Field names only, no parsing rules |

- Metes and bounds: a paper on Esri's COGO Reader calls the typing "labour-intensive" and "prone to data entry typos", and keeps a person checking the OCR output — [FIG 2025](https://fig.net/resources/proceedings/fig_proceedings/fig2025/papers/ts07i/TS07I_leslie_hodson_et_al_13540.pdf)
- Benchmark only (uses ML, not allowed here): a trained pipeline put 85.58% of old deeds in the right square mile, not the right parcel — [arXiv 2509.05829](https://arxiv.org/html/2509.05829v2)

### Inferences
- Reuse the Deed Machine's structure, but add tests: its rule drops the words after "addition to", so two same-named additions to different towns in one county could merge (my reading of the code).
- Do not copy pyTRS code. Township/range rules must be written fresh.

### Gaps
- MISMO's license terms were not checked. No open rule set found for Texas survey/abstract descriptions.

## 3. What match rates are published?

### Takeaway
In the four studies below, rules on imperfect keys linked 59-78% of records. Vendors claim 85-99% with parcel numbers and addresses but do not show the method. Few papers report a false-match rate, and I found none for judgments to property owners.

### Cited Findings

| Link | Rule | Linked | False-match evidence |
|---|---|---|---|
| CoreLogic mortgages to HMDA | 7 fields, 7 rounds, strict first | [59.2% of 152.7M; 76% of matches came in the strict round](https://assets.aeaweb.org/asset-server/files/23698.pdf) | None reported |
| LoanPerformance to HMDA | 6 stages; common lender names matched by hand | [about 70%](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr368.pdf) | None reported |
| Credit bureau mortgages to HMDA | Exact match, unique only | [61.2%, about 80% of the possible maximum](https://static.cambridge.org/content/id/urn:cambridge.org:id:article:S0022109023001114/resource/name/S0022109023001114sup001.pdf) | None measured |
| CoreLogic property file to Census addresses | Address | [63.4%; 77.5% when the address is complete](https://www.census.gov/content/dam/Census/library/working-papers/2014/adrm/carra-wp-2014-06.pdf) | None |
| Cotality property ID | Not explained | [99.2% claimed](https://www.cotality.com/products/clip); [91% on one 2M-record customer file](https://www.cotality.com/resources/article/property-data-in-databricks) | None |
| Liens and judgments to people (LexisNexis) | Proprietary | Not stated | [Hand check of 1,000: 995 correct, 5 maybe, 0 wrong](https://www.advcredit.com/linked_docs/liens_judgments_whitepaper.pdf) (vendor's own test) |

- About 96% of civil judgment records and 50% of tax liens carry no Social Security number — [LexisNexis white paper](https://www.advcredit.com/linked_docs/liens_judgments_whitepaper.pdf)
- From July 2017 credit bureaus required name, address, and SSN and/or birth date on public records. Civil judgments were "removed entirely" — [CFPB](https://files.consumerfinance.gov/f/documents/cfpb_consumer-credit-trends_public-records_022018.pdf)
- Address matters most. In a Census test, false matches when candidates were grouped mainly by address were 0.005% (Medicare file) and 0.185% (commercial file). Grouped by name and birth date with no address, they were 0.262% and 4.177%. The authors warn the commercial figure runs high; that file lacked day of birth. The method is probabilistic, so a benchmark only — [Census working paper 2014-02](https://www.census.gov/content/dam/Census/library/working-papers/2014/adrm/carra-wp-2014-02.pdf)
- Name-based historical linking: reviewers judged 15-37% of links from widely used algorithms wrong — [Bailey et al.](https://ideas.repec.org/a/aea/jeclit/v58y2020i4p997-1044.html). Others report under 5% false for a number of methods, trading away coverage — [Abramitzky et al.](https://ideas.repec.org/p/nbr/nberwo/25825.html)

### Inferences
- This supports the current grades: name plus address can be strong, name plus state cannot. We usually have no birth date at all, so our name-only errors would likely be worse than the 4.2% above.
- For deeds and mortgages, set the goal as "share linked at 99% precision" by county, not one national rate.

### Gaps
- No published deed-to-assessor match rate found. Zillow's FAQ says documents that give only a legal description cannot be mapped systematically ([excerpt only](https://www.zillow.com/research/ztrax/ztrax-faqs)).

## 4. Where does the law put a parcel number or a debtor address on the document?

### Takeaway
Nevada, Washington, Virginia (localities with a parcel ID system), New Jersey and Tennessee deeds, and Pennsylvania counties that opted in are the strongest for parcel numbers. Debtor addresses are required in several large states. **Florida's address rule is about the creditor, not the debtor**, so it does not help find the debtor.

### Cited Findings

**Parcel number on the recorded document**

| State | Rule | Covers |
|---|---|---|
| Nevada | Recorder "shall not record" without it, if one is assigned; need not check it is right — [NRS 111.312](https://www.leg.state.nv.us/nrs/NRS-111.html) | Deeds, mortgages, liens |
| Washington | First page: parcel number plus short legal (lot/block/plat or section/township/range) — [RCW 65.04.045](https://app.leg.wa.gov/rcw/default.aspx?cite=65.04.045) | Recorded instruments |
| Virginia | Clerks "shall require" it where the locality has a parcel ID system — [17.1-252](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-252/) | Deeds and other real property instruments |
| New Jersey | Tax-map lot and block, or a statement that none is assigned; mortgage releases and assignments must cite the mortgage's book and page — [P.L. 2011 c.217](https://pub.njleg.gov/bills/2010/PL11/217_.HTM) | Deeds; mortgage releases |
| Tennessee | Parcel ID or sworn affidavit — [CTAS on 66-24-122](https://ctas.tennessee.edu/eli/parcel-identification-number) | Deeds, **not** mortgages |
| Pennsylvania | Only where the county passed an ordinance — [16 P.S. 9781.1](https://codes.findlaw.com/pa/title-16-ps-counties/pa-st-sect-16-9781-1/) | Deeds, mortgages, others |
| North Carolina | County may choose a parcel-number index — [GS 161-22.2](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_161/GS_161-22.2.html) | All, if adopted |
| Florida | Blank on the deed form; leaving it out has no effect — [689.02](https://www.flsenate.gov/Laws/Statutes/2025/689.02) | Warranty deeds |
| Ohio | Each county's auditor and engineer set conveyance standards — [319.203](https://codes.ohio.gov/ohio-revised-code/section-319.203) | Varies by county |
| Utah | County recorder may require it; legal description required (text superseded March 2025) — [17-21-20](https://le.utah.gov/xcode/Title17/Chapter21/C17-21-S20_2022050420220701.pdf) | Varies by county |
| Nebraska | Index kept by section, township, range — [23-1513](https://nebraskalegislature.gov/laws/statutes.php?statute=23-1513) | Legal description |

**What a judgment lien must show about the debtor**

| State | Debtor address | Other identifiers |
|---|---|---|
| [Nevada](https://www.leg.state.nv.us/nrs/NRS-017.html) | Yes | Last 4 of license or SSN; **parcel number, property address and a sworn ownership statement** if the debtor owns the property when recorded |
| [Texas](https://texas.public.law/statutes/tex._prop._code_section_52.003) | Yes, or how and where served | Birth date, last 3 of license and SSN, if available |
| [California](https://california.public.law/codes/code_of_civil_procedure_section_674) | Last known, plus service address | Last 4 of SSN and license, if known |
| [Arizona](https://www.azleg.gov/ars/33/00967.htm) | Last known, plus service address | Birth date, license, SSN if volunteered; "not known" allowed |
| [Oregon](https://oregon.public.law/statutes/ors_18.042) | If known | Birth year, last 4 of SSN and license, if known |
| [Ohio](https://codes.ohio.gov/ohio-revised-code/section-2329.02) | Last known, no PO box (version effective Oct 24, 2024) | None |
| [Michigan](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2805) | Last known | Last 4 of SSN or tax ID; no legal description needed |
| [Minnesota](https://www.revisor.mn.gov/statutes/cite/548.09) | Home and postal address, by affidavit | Occupation |
| [North Carolina](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-233.html) | If known | None |
| [Florida](https://www.flsenate.gov/Laws/Statutes/2025/55.10) | **No**: the lienholder's address is what is required | None |

- Private federal judgments become liens "in the same manner" as state judgments — [28 USC 1962](https://www.law.cornell.edu/uscode/text/28/1962). Judgments for the United States need a certified abstract filed like a federal tax lien notice — [28 USC 3201](https://www.law.cornell.edu/uscode/text/28/3201)

### Inferences
- A federal judgment reaches a parcel through its **recorded abstract** in the county, so state content rules decide what we can match. The docket alone is weaker.
- These laws govern the document, not the vendor's index. Check whether each stored index actually shows the parcel number or address before counting on it.

### Gaps
- Texas requires a grantee mailing address ([11.003](https://texas.public.law/statutes/tex._prop._code_section_11.003)); I found no parcel-number rule, but did not prove there is none.
- Ohio's address rule is quoted from a version effective October 2024. I did not check what older certificates had to show.
- Illinois appears to require the debtor's last known address ([excerpt only](https://www.ilga.gov/documents/legislation/ilcs/documents/073500050K12-101.htm)). New York, Georgia, Wisconsin and Colorado pages did not open. This is not a 50-state survey.

## 5. How do teams check rule-based links without a truth set?

### Takeaway
Use three checks together: pairs that must not link, a field the rule never used, and a random hand sample. To claim 99% precision, 299 independent links with zero errors is the minimum.

### Cited Findings
- Negative controls: 23 of 7,558 people known to be alive were wrongly linked to a death record (0.3%). Several matches where only one is possible also reveals false links, but gives only a minimum rate — [Harron et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC7261400/)
- Decoys: add made-up records that cannot be real matches and count how many get linked. Its authors say it works with any linking method — [arXiv 2503.20627](https://arxiv.org/pdf/2503.20627v3)
- Unused field: Nolte et al. checked map distance after matching on parcel number — [paper](https://repository.library.noaa.gov/view/noaa/69519/noaa_69519_DS1.pdf)
- With zero errors in n trials, the 95% upper bound is about 3/n — [Rule of three](https://en.wikipedia.org/wiki/Rule_of_three_(statistics))

Hand-checked links needed for a claim at 95% one-sided confidence (exact binomial, computed here):

| Precision claimed | 0 errors | 1 error | 2 errors | 5 errors |
|---|---|---|---|---|
| 95% | 59 | 93 | 124 | 208 |
| 98% | 149 | 236 | 313 | 523 |
| 99% | 299 | 473 | 628 | 1,049 |
| 99.5% | 598 | 947 | 1,258 | 2,100 |

### Inferences
- **Free truth set:** where a stored index holds both a parcel number and a legal description, run the legal-description rule blind and score it against the printed number. That gives thousands of checks with no hand work. The printed number can itself be wrong (Nevada recorders need not verify it), so review disagreements.
- Elsewhere, link by legal description, then test whether the grantee matches the parcel's owner, a field the rule did not use. Repeat with lots shuffled inside the same subdivision to get the chance rate.
- Errors cluster: one wrong subdivision alias can break hundreds of links. Sample by subdivision, so 299 checks means 299 different subdivisions.
- Report each rule and county separately. One pooled number would hide a bad county.

### Gaps
- No source found that sets a standard sample size for deed-to-parcel links.
