# Free public data sources for the Northeast and Mid-Atlantic (CT, ME, MA, NH, RI, VT, NY, NJ, PA, DE, MD, DC): what exists, what the repo has, what is still missing

Scope and method. Checked 2026-12-01. "Configured" means a `source_id` under `/home/user/equity/config/**`, an id registered in `src/equity/**`, or a row in `docs/gaps.md`. Inventory commands: `grep -rhoE "^source_id: *<st>\." config` plus a grep of `src` for quoted ids. Earlier repo research was read first so known items are not repeated: `reports/Data source gap analysis.md`, `reports/More free judgment sources.md`, `reports/Recorder data records laws by state.md`, `docs/sources/*.md`. New candidates were checked live with the Socrata Discovery API (`api.us.socrata.com/api/catalog/v1`), the WPRDC CKAN API, ArcGIS Online search, ArcGIS REST `?f=json` and `returnCountOnly`, curl status codes, robots.txt and web search. "(bg)" marks background knowledge with no fetched source. Those items are repeated under Gaps.

---

## Q1. Per jurisdiction: which free sources exist per category, and which are already in config/?

### Takeaway
The repo already covers the main free statewide layers in all 12 jurisdictions. That means parcels everywhere, CT/NY/PA/RI/DC business registries, CT UCC and SOTS liens, NY tax and child-support warrants, NYC ACRIS, Philadelphia RTT, the Allegheny/WPRDC lien and foreclosure dockets, NJ sheriff sales in 16 of 21 counties, DE/VT top-delinquent lists, MD SDAT transfers and the DC OTR extracts. The real gaps are a short list of named lists still not loaded: the **CT DRS 90-day delinquency list** (statewide, names and addresses, free on email request), the **NY DTF Top-100 delinquent lists** (HTML, includes pre-2025 warrants that `v7ua-z23v` lacks), the **DC annual tax lien sale list PDFs**, the **Boston Notice of Tax Taking PDFs**, WPRDC's **Pittsburgh PLI violations** and **Allegheny conservatorship filings**, and a few PA county judicial-sale layers. Private civil judgments, mechanics liens, HOA liens, recorded federal tax liens outside NYC, and probate are still not free in bulk anywhere in the region.

### Already configured (do not re-research)
| State | Configured source_ids (abridged) | Source |
|---|---|---|
| CT | `ct.statewide.parcels`, `ct.cama.sales`, `ct.sos.business`, `ct.sots.liens` (data.ct.gov `xfev-8smz`, UCC plus SOTS lien filings incl. judgment liens on personal property), `ct.dcp.licenses` (`ngch-56tr`), `ct.dmv.dealers`, `ct.opm.equalized_grand_list` | `config/liens/ct.sots.liens.yaml`; `config/licenses/ct.dcp.licenses.yaml` |
| ME | `me.statewide.parcels` (MEGIS organized towns: owner plus mailing address) | `config/states/me.yaml` |
| MA | `ma.statewide.parcels`, `ma.cambridge.short_term_rentals`, `ma.framingham.unclaimed_checks` | `config/` grep |
| NH | `nh.statewide.parcels`, `nh.nrpc.parcels`, `nh.statewide.zoning` | `config/` grep |
| RI | `ri.statewide.parcels` (no owners), `ri.providence.parcels`, `ri.providence.unclaimed_property`, `ri.sos.business` (weekly new-entity export), `ri.statewide.zoning` | `config/states/ri.yaml` |
| VT | `vt.statewide.parcels`, `vt.tax.property_transfers` (+ `_archive`), `vt.tax.top100_individuals`, `vt.tax.top100_businesses`, `vt.dfs.licenses`, `vt.statewide.zoning` | `config/` grep |
| NY | ~60 ids: `ny.dtf.tax_warrants` (`v7ua-z23v`), `ny.dtf.child_support_warrants` (`8pp4-isha`), `ny.sos.business`, `ny.sos.name_history`, `ny.statewide.parcels`, `ny.local_rolls.parcels`, `ny.nyc.acris.real/personal`, `ny.nyc.oath.judgments` (`jz4z-kudi`), `ny.nyc.tax_lien_sale`, `ny.nyc.dof.past_due_charges`, `ny.nyc.evictions`, HPD OMO/HWO charges, HPD litigation and registration contacts, `ny.tompkins.foreclosure_parcels`, Syracuse code, vacant and unfit lists, `ny.dot.surplus_sold`, `ny.abo.state_authority_property`, ~35 DOS/DOL/SLA/DMV/OCM license lists, `ny.ucs.attorneys` | `config/` grep; `src` grep |
| NJ | `nj.statewide.parcels` (owner names redacted), `nj.monmouth.parcels`, sheriff sales for 16 counties (Atlantic, Bergen, Burlington, Camden, Cape May, Cumberland, Essex, Gloucester, Hudson, Hunterdon, Middlesex, Monmouth, Morris, Passaic, Salem, Union), `nj.dol.wage_watchlist`, `nj.dol.wall`, `nj.treasury.unclaimed_owners`, `nj.dca.code_links` | `config/` grep; `docs/gaps.md` |
| PA | `pa.dos.business` (`xvd7-5r2c`), `pa.dli.uc_liens`, `pa.dli.bwc_noncompliance`, `pa.dli.bllc_noncompliance`, `pa.dobs.non_depository`, Philadelphia (parcels, RTT, tax delinquencies, sheriff sales, L&I violations, fines, appeals, permits, demolitions, clean-seal, business licences), Allegheny/Pittsburgh (parcels, assessments, tax liens, foreclosures, sheriff sales, delinquent taxes, property sales, treasury sales, condemned properties, PLI permits, licences), parcels for 14 counties, sale lists for Berks, Cumberland, Lehigh, Montgomery, Washington and West Chester | `config/` grep |
| DE | `de.statewide.parcels` plus Kent, New Castle and Sussex parcels; `de.revenue.top_delinquent_personal/business`; New Castle and Sussex sheriff sales; `de.revenue.business_licenses` (+historical); DPR, DPS, DNREC and notary licence lists | `config/` grep |
| MD | `md.statewide.parcels` plus 9 county parcel layers; `md.sdat.transfers_1..3`; Baltimore City tax sale 2026, lien-certificate sale, in-rem candidates, vacant notices and citation liens; `md.prince_georges.foreclosures` (`cni6-nr5g`); `md.st_marys.tax_sale`; `md.mhic.guaranty_fund_awards`; Montgomery licence lists | `config/` grep |
| DC | `dc.statewide.parcels` (ITS public extract), `dc.otr.delinquent_taxes`, `dc.otr.property_sales`, `dc.otr.vacant_blighted`, `dc.dob.building_permits`, `dc.dlcp.business` (beneficial owners), `dc.boe.voter_file` | `config/liens/dc.otr.*.yaml`; `src` grep |

Already researched and recorded as not built or blocked in `docs/sources/` (not repeated as new): MA DOR delinquent list (search form only, anti-forgery token), RI Top-100 (Cloudflare), NJ SR-1A deed file (known, no config id found), CT real-estate sales `5mzw-sjtu` (no names), MD District Court eviction data `mvqb-b4hf` (no party names), MD District Court civil-judgment bulk ($2,775), NJ civil judgment docket (sold), NJ LFCP (Imperva), NY court landlord-tenant XML (Cloudflare), the paid or absent business registries (MA, ME, NH, NJ, MD, DE, VT), and the paid or absent unclaimed-property files. Sources: `docs/sources/blocked-alternatives.md`, `docs/sources/gap-states.md`, `docs/sources/business-registry-sources.md`, `docs/sources/judgment-sources.md`, `docs/sources/recorder-sources.md`.

### Cited Findings: missing sources, by jurisdiction (statewide first, then large counties and cities)

**Connecticut**
- **State tax liens/delinquents: CT DRS 90-Day Delinquency List (MISSING).** C.G.S. § 12-7a requires DRS to keep a public list of state taxes unpaid more than 90 days after appeal rights expire. The list includes **names, addresses, tax type and amount due**. The full list is sent as an electronic file on email request to DRS@ct.gov. Format: electronic file on request. Update: not stated. Cost: free. Blocker: request-only, so it cannot be fetched by a crawler. — [CT DRS 90-Day Delinquency List page](https://portal.ct.gov/DRS/DRS-Commissioner/90-Day-Delinquency-List/90-Day-Delinquency-List) (fetched 2026-12-01: no file link on the page, only the mailto). portal.ct.gov robots.txt disallows only `/sitecore/*` and training paths (curl, 2026-12-01).
- DRS has also published "Top 50" delinquent business and income-tax lists, reported as quarterly. The coverage found is 2009–2020, so the current status is unverified. — [Hartford Business](https://hartfordbusiness.com/article/drs-publishes-list-of-50-top-business-tax-scofflaws/); [Patch](https://patch.com/connecticut/farmington/connecticuts-top-50-delinquent-personal-income-taxpayers-revealed-0)
- **Civil judgments: CT Judicial Branch bulk civil data** goes to "authorized third parties" through an online portal. The data dictionary is public, and the policy has been in place for more than a decade. Blocker: authorization or agreement, terms unknown. Small claims (cases filed on or after 2017-09-01) are searchable one case at a time. — [Pew 2023](https://www.pew.org/en/research-and-analysis/fact-sheets/2023/09/how-to-share-civil-justice-data-with-third-parties-to-improve-public-knowledge-over); [CT small claims](https://jud.ct.gov/smallclaims.htm). Repo already lists "CT bulk civil" as needs-request (`docs/sources/blocked-alternatives.md`).
- Foreclosures: data.ct.gov `jfkq-xawu` "Monthly Foreclosures in CT" is aggregate only and last updated 2022-12-02 (Socrata catalog, 2026-12-01). Not useful.
- Recorder, mechanics, federal tax liens, probate: kept by the 169 town clerks and 54 probate courts. No free bulk found. Ranked as a records-request target (CT ranked 10th, cost cap under § 1-212) — `reports/Recorder data records laws by state.md`.

**Maine**
- No statewide free named lien, judgment or delinquent list found. Maine Revenue Services publishes no delinquent list in the results. 36 M.R.S. § 1281 covers delinquent property tax in unorganized places. — [36 M.R.S. § 1281](https://www.legislature.maine.gov/legis/statutes/36/title36sec1281.html)
- Courts: re:SearchMaine requires registration for remote access, is phased in by county, and the public may view at courthouses. Blocker: login. — [Maine Judicial Branch eCourts access](https://www.courts.maine.gov/ecourts/access.html); [NEFAC critique](https://nefac.org/news/nefac-to-maine-judicial-branch-online-court-records-system-broken-pressing-concern-for-public/)
- Business and UCC: InforME paid ($600/month full) — `docs/sources/business-registry-sources.md`.
- Recorder: 33 M.R.S. § 751 (2026) reportedly limits bulk downloads to counties that agree in writing — `reports/Recorder data records laws by state.md`.

**Massachusetts**
- **Municipal tax liens: Boston "Notice of Tax Taking" PDFs (MISSING, buildable with PDF parsing).** boston.gov posted hundreds of one-parcel PDFs in 2026-10 (`2025_6053_Constable_All_Parcels_LIVE_PartNNN.pdf`). Each is a DOR-form notice under G.L. c. 60 § 53 announcing a taking on 2026-10-27. It gives the parcel ID (e.g. `15-01313-000`), the address, and a page-2 "List of parcels to be taken" that must name "all owners known to the collector". Format: text PDF, one per parcel. Cost: free. boston.gov robots.txt disallows only `/sites/README.txt`. — [example PDF](https://www.boston.gov/sites/default/files/file/2026/10/2025_6053_Constable_All_Parcels_LIVE_Part523.pdf) (downloaded and text-extracted 2026-12-01); [Boston tax title process](https://boston.gov/departments/law/what-tax-title-process). Gap: there is no index page, so the URLs must be enumerated, and owner text on page 2 was not confirmed for every part.
- After certification, Boston's tax liens are recorded at the Suffolk Registry, and foreclosure is a Land Court petition. — [Boston tax title](https://boston.gov/departments/law/what-tax-title-process)
- State tax: DOR Public Disclosure list (over $25,000) is a search portal only. Already recorded as held back. — [mass.gov](https://www.mass.gov/how-to/view-the-public-disclosure-tax-delinquents-list); [portal](https://web.dor.state.ma.us/dorportal/TaxDelinquents)
- Code: Cambridge "Housing Code Violations" `f8su-kv88` (updated 2026-11-30) has `mbl`, address and violation fields. It carries no owner field, so the owner comes from the parcel join. Cambridge "Housing Foreclosures" `y82j-c2bw` is counts only (Socrata catalog, 2026-12-01).
- Boston open data: `data.boston.gov` now redirects (Cloudflare 302) to an "OpenGov Status" page, and the CKAN API returned HTML (curl 2026-12-01). Analyze Boston availability is unverified.
- Courts: MassCourts public portal responds 200. Bulk terms were not checked here. The Trial Court publishes aggregates only — `docs/sources/judgment-sources.md`.

**New Hampshire**
- No statewide named lien or delinquent list found. Business registry: QuickStart has no bulk — `docs/sources/business-registry-sources.md`.
- Recorder: nhdeeds.org (multi-county free search) responds 200. It is search only, and no bulk product was found. Under RSA 91-A, "citizens" access wording is ambiguous — `reports/Recorder data records laws by state.md`.

**Rhode Island**
- RI Division of Taxation Top-100 income and business delinquents (statutory, cases not on appeal): `tax.ri.gov/guidance/reports/top-100` returns **403** to curl (Cloudflare). Blocked, consistent with `docs/sources/gap-states.md`. — [RI Top 100](https://tax.ri.gov/guidance/reports/top-100)
- Courts: RI planned re:Search (Tyler) public online access, but launch status is unconfirmed. — [NEFAC](https://nefac.org/news/nefac-rhode-island-partners-again-offer-guidance-as-state-prepares-launch-of-online-court-records-system/)
- Parcel owners: the statewide RIGIS layer has no owner fields (only Providence is configured). Owners sit in 39 municipal assessor systems — `config/states/ri.yaml`.

**Vermont**
- Courts: the Vermont Judiciary Public Portal gives anonymous users limited case and hearing information. Family and probate records are barred from internet access by statute. — [VT Public Portal](https://vtcourts.gov/about-vermont-judiciary/public-portal)
- Business: the SOS bulk download API returns 401 (login) — `docs/sources/business-registry-sources.md`. Everything else free (transfers, top-100) is already configured.

**New York**
- **State tax warrants before 7/1/2025: NY DTF "Top 100 delinquent taxpayers" individuals and businesses (MISSING).** HTML table with rank, taxpayer name, tax type, **warrant ID**, filed amount, total filed balance, filed date and county. Updated 2026-07-01. Free. tax.ny.gov robots.txt does not disallow `/enforcement/`. This adds older warrants that `v7ua-z23v` ("Beginning 7/1/2025") does not hold. — [Top 100 individuals](https://www.tax.ny.gov/enforcement/delinquent-taxpayers-individuals.htm) (fetched 2026-12-01); [businesses page](https://www.tax.ny.gov/enforcement/delinquent-taxpayers-businesses.htm) (200)
- **County in-rem tax foreclosure lists (MISSING, mostly PDF).** Erie County In Rem 172/173 auction was held 2026-08-26, and In Rem 174 is expected in 2027 (redemption deadline 2026-07-06). Monroe County In Rem 150 has a judgment dated 2026-08-18 and a 9/2/2026 auction list, but **that PDF is a scanned image with no text layer** (pdftotext returned nothing), so OCR is needed. Onondaga's auction page is at onondaga.gov/rpts/auction. — [Erie auction info](https://www3.erie.gov/ecrpts/auction-foreclosure-information); [Erie In Rem 174 FAQ](https://www3.erie.gov/ecrpts/sites/www3.erie.gov.ecrpts/files/2026-05/in-rem-174-frequently-asked-questions.pdf); [Monroe list](https://www.monroecounty.gov/files/finance/auction-2026/9-2-2026%20Auction%20list.pdf); [Onondaga](https://onondaga.gov/rpts/auction/). Only `ny.tompkins.foreclosure_parcels` is configured.
- Code (NYC): HPD "Housing Maintenance Code Violations" `wvxf-dwi5` (updated 2026-12-01) is not configured. HPD charges and registration contacts already are. These are violations, not liens. Use them as a distress flag. — Socrata catalog, 2026-12-01.
- Buffalo: `data.buffalony.gov` has "2026 Final Assessment Roll" `4t8s-9yih` and Property Sales `tndx-c4xz`. The sales file has no name fields in its column list. The assessment-roll owner fields were not confirmed, and statewide `7vem-aaz7` (already configured as `ny.local_rolls.parcels`) likely overlaps. — Socrata catalog, 2026-12-01.
- Mechanics liens are filed in the county clerk's office (NY Lien Law § 10), not with the NYC City Register, so ACRIS does not hold them. (bg) — [NY Lien Law § 10](https://www.nysenate.gov/legislation/laws/LIE/10)
- Courts: WebCivil Supreme (`iapps.courts.state.ny.us/webcivil`) returns **403** to curl (2026-12-01). Blocked.

**New Jersey**
- **Civil judgments: NJ Judiciary statewide Judgment Search** covers lien judgments from 1984 to the present, searchable by party name, judgment number or docket. Blocker: `portal.njcourts.gov` serves a "NJCourts Online: Login" page with an Imperva-style injected script to unauthenticated curl (2026-12-01). Civil and foreclosure public access requires registration, and bulk access is the paid Electronic Access Program. — [NJ judgment search URL](https://portal.njcourts.gov/webe40/JudgmentWeb/jsp/judgmentSearchResult.faces); [NJ Courts public access](https://www.njcourts.gov/ht/node/493106)
- Tax sales: municipal tax sale lists are posted by individual towns as PDFs. Examples are Bayonne (2026-04-15 notice), Camden City (Aug 2026 publication), Absecon 2026 and North Bergen 2025. Paterson auctioned liens on 1,224 parcels for 2025 taxes and sewer fees. No statewide feed exists. Blocker: 564 separate municipal PDFs. — [Bayonne](https://www.bayonnenj.org/_Content/pdf/notices/2026-04-15-Tax-Sale-Notice.pdf); [Camden](https://www.camdennj.gov/wp-content/uploads/2026/08/August-2026-Full-Value-Publishing-1.pdf); [North Bergen](https://www.northbergen.org/_Content/pdf/Advertised-Tax-Sale-List-2025.pdf); [Paterson](https://www.aol.com/articles/paterson-auctioning-tax-liens-1-194741824.html)
- Sheriff sales: 5 of 21 counties are not configured: Mercer, Ocean, Somerset, Sussex and Warren. Their hosting was not verified in this pass.
- NJ SR-1A deed file: grantor and grantee names and addresses, statewide yearly. It is documented in `docs/sources/recorder-sources.md`, but no `nj.*` source_id for it exists in config. `src/equity/matching/resolve.py:1966` notes "SR-1A is blank" for owner names.

**Pennsylvania**
- **Pittsburgh PLI/DOMI/ES Violations Report (MISSING).** WPRDC, **CC0**, 653,152 rows. Fields include `casefile_number`, `parcel_id`, `address`, `status`, `violation_description`, `court_date`, **`docket_number`**, `court_decision`. Updated 2026-12-01. CKAN datastore API. — [WPRDC dataset](https://data.wprdc.org/dataset/pittsburgh-pli-violations-report) (API checked 2026-12-01)
- **Allegheny County Conservatorship Filings (MISSING).** WPRDC, CC BY. 582 rows of Act 135 blighted-property conservatorship petitions with `pin`, `filing_date`, `case_id`, **`party_type`, `party_name`**. Updated 2026-09-08. — [WPRDC dataset](https://data.wprdc.org/dataset/allegheny-county-conservatorship-filings)
- **Carbon County Judicial Sale Parcels (MISSING).** ArcGIS MapServer, 137 rows. Fields include **Owner, SecondOwner, Address1-3, City, State, Zip**, TC_Owner, Minimum_Bid_Amount, Status, Final_Purchase_Price. Modified 2026-11-16. — [layer](https://gis.carboncounty.com/arcgis/rest/services/Judicial_Sale_Parcels/MapServer/0)
- Pike County "Judicial Sale 2026": 7 rows with Name and mailing address. A county-unidentified "TaxDelinquency" upset-sale layer (owner CCIntern): 7 rows with Owner_Name and mail fields. Both are too small to prioritise. — [Pike](https://services6.arcgis.com/xIGA1KfsQZHmSD90/arcgis/rest/services/Judicial_Sale_2026/FeatureServer/0); [TaxDelinquency](https://services3.arcgis.com/HDjl48g0Y109Q9wX/arcgis/rest/services/TaxDelinquency/FeatureServer/0)
- Altoona (Blair) "2026 Judicial Sale Properties" FeatureServer exists (AGOL item modified 2026-06-05), but layer 0 returned "not found", so its structure is unverified. — [service](https://services9.arcgis.com/TVVKUhTNEViJGK4M/arcgis/rest/services/2026_Judicial_Sale_Properties_/FeatureServer)
- Child support liens: PA keeps a statewide electronic child-support lien docket. The lien search on the PA Child Support Website now sits behind a **Keystone ID login**. Blocker: login. — [PA CSWS](https://www.humanservices.dhs.pa.gov/CSWS/); [WFG summary](https://uww.wfgnationaltitle.com/index.php/Child_Support_Liens_in_Pennsylvania)
- Civil judgments, small claims and MDJ civil: individual dockets are free on the UJS portal. Multi-court bulk requests go to AOPC under the electronic case record policy, with fees set by schedule. Philadelphia FJD charges a **$25,000 flat fee** for all historical civil data. Blocker: fee. — [UJS public access policy](https://WWW.PACOURTS.US/Storage/media/pdfs/20211119/145411-amendedecrpolicyeffective1.1.22.pdf); [FJD fee schedule](https://www.courts.phila.gov/pdf/accesspolicy/FJD-Public-Access-Policy-with-Exhibits-and-Fee-Schedule.pdf)
- Professional licences: data.pa.gov `fwj2-whnj` "Pennsylvania Professional Licensee Data" was last updated 2022-07-01, so it is stale. — Socrata catalog, 2026-12-01.

**Delaware**
- Nothing new and free found beyond what is configured. data.delaware.gov returned no lien, judgment or foreclosure datasets in the catalog search (2026-12-01). The Division of Corporations has no bulk product and prohibits data mining. FOIA is limited to citizens — `docs/sources/business-registry-sources.md`; `reports/Recorder data records laws by state.md`.

**Maryland**
- **Probate/estates: Register of Wills Estate Search.** Covers all Register of Wills cases statewide with **decedent name, case number, date of death, personal representative, attorney, county, estate type and status**, updated daily. Format: HTML search (ASP.NET form). Cost: free. Blocker: **500-result cap per search** and no bulk or API. — [Estate Search FAQ](https://registers.maryland.gov/main/searchfaq.html); [search](https://registers.maryland.gov/RowNetWeb/Estates/frmEstateSearch2.aspx) (200 to curl, 2026-12-01)
- Tax sales: all 23 counties plus Baltimore City hold annual sales. The schedule is kept by the SDAT Tax Sale Ombudsman. Baltimore County posts a "Tax Sale Property Listing (Excel)", but **www.baltimorecountymd.gov returned 403** to WebFetch. Howard emails its final Excel only to registered bidders, and Prince George's 2026 sale has concluded. — [SDAT schedule](https://dat.maryland.gov/pages/tax-sale-schedule.aspx); [Baltimore County](https://www.baltimorecountymd.gov/taxsale); [Howard](https://howardcountymd.gov/finance/tax-sale); [PG](https://taxsale.princegeorgescountymd.gov/)
- Code: Montgomery "Housing Code Violations" `k9nj-z35d` (updated 2026-11-29) has address and case fields but no owner. "OCA Code Enforcement" `qdey-wt67` has citation amounts. "Real Property Taxes - 2026" `ejqm-j7xm` gives billed amounts by parcel with no owner and no delinquency flag. Low value. — Socrata catalog and views API, 2026-12-01.
- Foreclosure: opendata.maryland.gov `w3bc-8mnv` and `ftsr-vapt` are aggregate counts only (by county or ZIP).
- Courts: `casesearch.courts.state.md.us` returns **403** to curl, and the judiciary uses CAPTCHA. A new integrated portal launched 2026-03-14. Bulk District Court civil judgments cost $2,775 plus updates (form DCA-107). — [MD Judiciary 2026 release](https://www.mdcourts.gov/media/news/2026/pr20260303); [DCA-107](https://mdcourts.gov/sites/default/files/court-forms/district/forms/acct/dca107.pdf/dca107.pdf)

**District of Columbia**
- **Tax sales: OTR annual and discount Tax Lien Sale Lists (MISSING).** PDFs for 2021–2026 (2026: lists of 7/23/2026 and 8/18/2026; sale 2026-08-20), sold notices (2021–2026, partly on Box/SharePoint) and bid-back reports. Free. otr.cfo.dc.gov robots.txt disallows only Drupal core paths. Whether owner names appear in the list PDFs was not confirmed. — [OTR tax lien sale page](https://otr.cfo.dc.gov/page/real-property-tax-lien-sale-and-resources) (fetched 2026-12-01); [2026 list 8/18](https://otr.cfo.dc.gov/sites/default/files/dc/sites/otr/page_content/attachments/2026%20Tax%20Sale%20list%208.18.2026.pdf). The configured `dc.otr.delinquent_taxes` is the ITS-extract balance layer, not the sale list (`config/liens/dc.otr.delinquent_taxes.yaml`).
- DC GIS `Business_Licensing_and_Grants_WebMercator` MapServer also has ABCA liquor licence locations, Notary Public Locations, Home Occupancy Permits and Certificates of Occupancy. None is configured, and whether they carry person names was not checked. — [MapServer](https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Business_Licensing_and_Grants_WebMercator/MapServer)
- Recorder of Deeds: vendor-run search, no bulk. Superior Court: search only — `docs/sources/judgment-sources.md`.

### Category coverage summary (free and bulk only; C = configured, M = missing but free, B = blocked)
| Category | CT | ME | MA | NH | RI | VT | NY | NJ | PA | DE | MD | DC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| State tax liens/warrants | M (DRS 90-day, request) | – | B (form) | – | B (Cloudflare) | C | C + M (Top-100) | – | C (L&I UC liens) | C | – | – |
| Federal tax liens (recorded) | C (SOTS, entities) | – | – | – | – | – | C (ACRIS, NYC) | – | – | – | – | – |
| Mechanics / HOA liens | – | – | – | – | – | – | – | – | – | – | – | – |
| Code / municipal / water liens | C | – | M (Boston takings, PDF) | – | – | – | C (NYC, Syracuse) + M (HPD viol.) | – | C + M (PLI viol.) | – | C (Balt. citations) | C |
| Child support liens | – | – | – | – | – | – | C | – | B (login) | – | – | – |
| Civil judgments | C (SOTS judgment liens) | B | – | – | – | – | C (OATH) | B (login/paid) | B (fee) | – | B (fee/CAPTCHA) | – |
| Foreclosure / lis pendens | – | – | – | – | – | – | C (Tompkins) + M (Erie/Monroe PDFs) | C (sheriff) | C + M (conservatorship) | C (sheriff) | C (PG) | – |
| Tax sales / delinquent | – | – | M (Boston) | – | – | C | C (NYC) | B (564 town PDFs) | C + M (Carbon, Pike) | – | C (Balt. City, St Mary's) | M (OTR PDFs) |
| Recorder deeds/mortgages | C (CAMA sales) | B | – | – | – | C (PTT) | C (ACRIS) | M (SR-1A, known) | C (Phila RTT) | – | C (SDAT) | C (sales) |
| Parcel owners + mailing | C | C | C | C | partial (Providence) | C | C | C (no names) | partial (14 counties) | C | C | C |
| Business + officers | C | B | B | B | C (weekly) | B | C | B | C | B | B | C |
| UCC | C | B | B | B | B | B | C (ACRIS, NYC) | B | B | B | B | – |
| Probate | – | – | – | – | – | B (statute) | – | – | – | – | M (HTML, capped) | – |
| Licences | C | – | – | – | – | C | C | – | C | C | C (Montgomery) | M (DC GIS, unverified) |

Sources for this table are the findings above and `docs/sources/business-registry-sources.md` (UCC free only in CO, CT and OR).

### Inferences
- The best new item in the region is the **CT DRS 90-day list**. It is the only statewide state-tax delinquency list found with **names and addresses** for a full population (not a top-N list). One honest email gets it free. It should be treated as a recurring records request, not a crawler source.
- The **NY Top-100 pages** close a real gap in the loaded NY warrant data, because pre-July-2025 warrants were filed with county clerks and are not in `v7ua-z23v`.
- **Pittsburgh PLI violations** (with court docket numbers and parcel IDs) and **Allegheny conservatorship party names** plug directly into the existing WPRDC adapter pattern. They are the cheapest builds.
- Massachusetts and DC sale data exist only as PDFs. Boston's per-parcel tax-taking PDFs are machine-readable text. DC's list PDFs still need a field check.
- Across all 12 jurisdictions, private civil judgments, mechanics liens, HOA liens and probate remain request-only or paid, which matches the region-wide conclusion in `reports/More free judgment sources.md`.

### Gaps
- Whether DC OTR tax-sale PDFs and Boston page-2 owner lists carry owner names on every record was not checked beyond one Boston sample.
- NJ sheriff-sale hosting for Mercer, Ocean, Somerset, Sussex and Warren, and PA parcel layers for the 53 unconfigured counties (e.g. Delaware, Dauphin, Northampton, Westmoreland, Lackawanna), were not researched in this pass.
- Analyze Boston (Boston assessing with owner and mailing address, code violations) could not be reached: the host redirects to an OpenGov status page.
- RI municipal assessor owner data outside Providence (Warwick, Cranston) was not researched.
- NH, ME and VT: no free named lien or judgment source was found. This is absence of evidence from a limited search, not proof that none exists.
- NY Lien Law § 10 filing location is cited from statute and background knowledge; the page itself was not fetched.

---

## Q2. Which missing sources are buildable now (free, no login, robots-allowed, bulk or API), and which are blocked, and why?

### Takeaway
About eight missing sources can be built now with existing adapter types (CKAN/WPRDC, ArcGIS, HTML table, PDF). One more, the CT DRS list, is free but comes only by email. The blocked items fall into five groups: logins (NJ judgments, PA child-support liens, Maine courts, VT/MA/ME/NH registries), CAPTCHA or bot walls (MD Case Search, NY WebCivil, RI tax, NJ portal), fees (PA AOPC/FJD, MD District Court, ME InforME, most registries), legal caps (VT probate online bar, Maine bulk recorder statute) and format (Monroe scanned PDF, NJ municipal PDFs).

### Cited Findings: buildable now, ranked by value per effort
| # | Source | Format / API | Names + addresses | Size / update | Licence / robots | Fits adapter |
|---|---|---|---|---|---|---|
| 1 | Pittsburgh PLI/DOMI/ES Violations Report | CKAN datastore CSV ([WPRDC](https://data.wprdc.org/dataset/pittsburgh-pli-violations-report)) | Parcel ID + address; owner via `pa.allegheny.parcels` | 653,152 rows; daily (2026-12-01) | CC0 | WPRDC/CKAN, as for existing `pa.pittsburgh.*` |
| 2 | Allegheny Conservatorship Filings | CKAN CSV ([WPRDC](https://data.wprdc.org/dataset/allegheny-county-conservatorship-filings)) | `party_name`, `party_type`, PIN | 582 rows; updated 2026-09-08 | CC BY | Same |
| 3 | NY DTF Top-100 delinquent individuals + businesses | HTML table ([indiv.](https://www.tax.ny.gov/enforcement/delinquent-taxpayers-individuals.htm)) | Name, county, warrant ID, amounts | ~200 entities; updated 2026-07-01 | robots allows `/enforcement/` | `html_table.py` |
| 4 | Carbon County PA Judicial Sale Parcels | ArcGIS MapServer ([layer](https://gis.carboncounty.com/arcgis/rest/services/Judicial_Sale_Parcels/MapServer/0)) | Owner + full mailing address | 137 rows; 2026-11-16 | No licence in layer (not checked) | `arcgis_adapter.py` |
| 5 | Boston Notices of Tax Taking (FY2025 taxes) | Per-parcel text PDFs ([sample](https://www.boston.gov/sites/default/files/file/2026/10/2025_6053_Constable_All_Parcels_LIVE_Part523.pdf)) | Parcel ID, address, owners on page 2 | Hundreds of parts (Part288–Part761 seen); 2026-10 | robots permits | `pdf_lists.py`; needs URL enumeration |
| 6 | DC OTR Tax Lien Sale Lists 2021–2026 | PDF ([OTR page](https://otr.cfo.dc.gov/page/real-property-tax-lien-sale-and-resources)) | SSL + address; owner unverified | ~5,000+ properties a year (third-party estimate) | robots permits | `pdf_table.py` |
| 7 | NYC HPD Housing Maintenance Code Violations `wvxf-dwi5` | Socrata | Building-level; owner via HPD registration contacts (loaded) | Daily | NYC Open Data terms | `socrata.py` |
| 8 | Erie County NY In Rem lists | PDF ([Erie](https://www3.erie.gov/ecrpts/auction-foreclosure-information)) | Owner names likely (unverified) | Yearly | Not checked | `pdf_table.py` |
| 9 | CT DRS 90-Day Delinquency List | Electronic file by email ([CT DRS](https://portal.ct.gov/DRS/DRS-Commissioner/90-Day-Delinquency-List/90-Day-Delinquency-List)) | **Name, address, tax type, amount** | Statewide; update unknown | Statutorily public (§ 12-7a) | `person_lists.py`, from a file received by email |

### Cited Findings: blocked, with reason
| Source | Blocker | Evidence |
|---|---|---|
| NJ Judiciary Judgment Search (1984–present, statewide) | Login + bot script; bulk is the paid Electronic Access Program | `portal.njcourts.gov` serves a login page to curl (2026-12-01); [NJ Courts](https://www.njcourts.gov/ht/node/493106) |
| NJ municipal tax sale lists | 564 municipalities, separate PDFs; no aggregate | [Bayonne](https://www.bayonnenj.org/_Content/pdf/notices/2026-04-15-Tax-Sale-Notice.pdf), [North Bergen](https://www.northbergen.org/_Content/pdf/Advertised-Tax-Sale-List-2025.pdf) |
| PA child support lien docket | Keystone ID login | [PA CSWS](https://www.humanservices.dhs.pa.gov/CSWS/) |
| PA UJS / AOPC bulk; Philadelphia FJD civil | Fee ($25,000 FJD historical flat fee); AOPC handles multi-court requests | [FJD fee schedule](https://www.courts.phila.gov/pdf/accesspolicy/FJD-Public-Access-Policy-with-Exhibits-and-Fee-Schedule.pdf); [UJS policy](https://WWW.PACOURTS.US/Storage/media/pdfs/20211119/145411-amendedecrpolicyeffective1.1.22.pdf) |
| MD Judiciary Case Search | CAPTCHA, 403 to curl; bulk District Court judgments $2,775 | [MD Judiciary](https://www.mdcourts.gov/media/news/2026/pr20260303); [DCA-107](https://mdcourts.gov/sites/default/files/court-forms/district/forms/acct/dca107.pdf/dca107.pdf) |
| MD Register of Wills Estate Search | HTML only, 500-result cap, no bulk | [FAQ](https://registers.maryland.gov/main/searchfaq.html) |
| Baltimore County MD tax sale Excel | 403 to fetch tools | [baltimorecountymd.gov/taxsale](https://www.baltimorecountymd.gov/taxsale) |
| Howard County MD tax sale list | Emailed only to registered bidders | [Howard](https://howardcountymd.gov/finance/tax-sale) |
| NY WebCivil Supreme | 403 to curl | curl 2026-12-01 |
| Monroe County NY In Rem list | Scanned image PDF (OCR needed) | [Monroe list](https://www.monroecounty.gov/files/finance/auction-2026/9-2-2026%20Auction%20list.pdf) |
| RI Top-100 delinquents | Cloudflare 403 | curl 2026-12-01; [RI Top 100](https://tax.ri.gov/guidance/reports/top-100) |
| MA DOR delinquent list | Search form with anti-forgery token | [MA DOR portal](https://web.dor.state.ma.us/dorportal/TaxDelinquents); `docs/sources/gap-states.md` |
| CT Judicial bulk civil | Authorization or agreement | [Pew](https://www.pew.org/en/research-and-analysis/fact-sheets/2023/09/how-to-share-civil-justice-data-with-third-parties-to-improve-public-knowledge-over) |
| Maine re:SearchMaine | Registration for remote access | [Maine eCourts](https://www.courts.maine.gov/ecourts/access.html) |
| VT probate and family records | Statute bars internet access | [VT Public Portal](https://vtcourts.gov/about-vermont-judiciary/public-portal) |
| ME, MA, NH, NJ, MD, DE, VT business registries | Paid, login or none | `docs/sources/business-registry-sources.md` |
| Boston open data (Analyze Boston) | Host redirects to an OpenGov status page | curl 2026-12-01 |

### Inferences
- Items 1–4 and 7 in the buildable table can be built today as config-only additions, because the adapters already exist.
- Items 5, 6 and 8 need PDF parsing and a field check first.
- Item 9 is a records request. Because it is statewide, carries addresses and is free, it should be the first request in the existing recorder records-request pilot (`reports/Recorder data records laws by state.md` already ranks CT as a pilot state).

### Gaps
- Licence terms for the Carbon County layer and the Erie PDFs were not read.
- The DC OTR PDF row count and owner-name presence were not measured.
- Whether CT DRS sends the 90-day list to any requester, including non-residents and commercial users, was not tested.

---

## Q3. State-specific laws that limit use

### Takeaway
The binding constraints in this region are **NJ Daniel's Law** (owner names are blank in bulk MOD-IV, and ongoing amendments add more redaction channels), **NJ's 2024 OPRA amendments** (commercial requesters must certify), **Delaware's citizens-only FOIA**, **Maine's voluntary-only bulk recorder rule**, **Vermont's statutory bar on online probate and family records**, **Allegheny County's ordinance removing names from sales data**, and **Pennsylvania's per-page recorder fees with market-priced bulk CAMA**. Court portals in MD, NY and NJ also use CAPTCHA, login or bot walls, so automated collection there is off-limits under the repo's policy.

### Cited Findings
- **NJ Daniel's Law:** MOD-IV bulk owner names are blank, while mailing addresses remain. The repo uses SR-1A grantee as an owner proxy. — `reports/Data source gap analysis.md` citing [NJ MOD-IV 2026](https://www.nj.gov/treasury/taxation/pdf/lpt/modiv-2026.zip). The repo also notes that covered owners are masked in every source, vendors included — `docs/sources/gap-states.md`.
- 2026 NJ bills would further amend Daniel's Law: A3518 (land-surveyor exemption, introduced 2026-01-13), S847/A4436 (authorized persons filing for covered minors), and a bill requiring the Office of Information Privacy to set up a verification process for redaction requests. None was confirmed enacted. — [BillTrack50](https://www.billtrack50.com/billdetail/1952078); [S847](https://pub.njleg.gov/Bills/2026/S1000/847_I1.HTM); [A4436](https://pub.njleg.gov/Bills/2026/A4500/4436_I1.HTM)
- **NJ OPRA (P.L. 2024, c. 16):** commercial requesters must certify, and the response window is 14 business days. Certification adds time but is not a bar. — `reports/Recorder data records laws by state.md` citing [GRC readable OPRA](https://nj.gov/grc/laws/act/Readable%20Version%20of%20OPRA%20(Sept%202024)(P.L.%202024,%20c.16).pdf)
- **Delaware FOIA:** citizens only, so it is a blocker for a non-resident requester. — [Ballotpedia DE](https://ballotpedia.org/Delaware_FOIA_procedures) via the recorder report.
- **Maine 33 M.R.S. § 751 (2026):** bulk registry downloads reportedly only where the county agrees in writing. — [33 M.R.S. § 751](https://www.mainelegislature.org/legis/statutes/33/title33sec751.pdf) via the recorder report.
- **Vermont:** courts may not allow internet access to family or probate case records. — [VT Public Portal](https://vtcourts.gov/about-vermont-judiciary/public-portal)
- **Pennsylvania:** recorder fees are $0.50/$1.50 per page (42 P.S. § 21051), and Commonwealth Court upheld market pricing for bulk CAMA data. The Allegheny sales file removes names by ordinance. — `reports/Recorder data records laws by state.md`; `docs/sources/recorder-sources.md`
- **New Hampshire RSA 91-A:** "citizens" wording is ambiguous for non-residents. — [MuckRock NH](https://muckrock.com/place/united-states-of-america/new-hampshire) via the recorder report.
- **CT C.G.S. § 12-7a:** makes the DRS delinquency list (names, addresses, amounts) public by statute. This is a favourable law. — [CT DRS](https://portal.ct.gov/DRS/DRS-Commissioner/90-Day-Delinquency-List/90-Day-Delinquency-List)
- **NY:** DTF says a filed tax warrant is equivalent to a civil judgment, and statewide warrants are filed with DOS from 2025-07-01. — `docs/sources/judgment-sources.md`. NY OCA housing-court tables are CC BY-NC-SA, non-commercial — `reports/Data source gap analysis.md`.
- **DC:** layers carry CC BY 4.0 (attribution). DC FOIA commercial users pay search, review and duplication costs. — `config/liens/dc.otr.*.yaml`; [D.C. Code § 2-532](https://code.dccouncil.gov/us/dc/council/code/sections/2-532)
- **Massachusetts:** Boston tax-taking notices are statutory public notices under G.L. c. 60 § 53. No reuse restriction was seen on boston.gov. — [sample notice](https://www.boston.gov/sites/default/files/file/2026/10/2025_6053_Constable_All_Parcels_LIVE_Part523.pdf)
- **Court bot controls:** MD Case Search CAPTCHA ([MD Judiciary](https://www.mdcourts.gov/media/news/2026/pr20260303)), NY WebCivil 403, NJ portal login and bot script, RI tax Cloudflare (all curl 2026-12-01). Under the repo's no-bypass policy, all four are out of scope for automation.

### Inferences
- For NJ, matching on owner names cannot use MOD-IV. Owner identity has to come from SR-1A grantees (where not masked), sheriff-sale defendants (already loaded) or Monmouth's parcel layer. Any NJ output should be checked against Daniel's Law takedown exposure before it is used for outreach.
- Requests to Delaware need a resident requester, and doing that lawfully needs owner and counsel sign-off (per the recorder report).

### Gaps
- Daniel's Law's exact 2026 statutory text, and whether it now reaches sheriff-sale or tax-sale publications, was not read in full.
- No primary source was found on MA, CT or NY restrictions on commercial reuse of the tax-delinquent lists themselves. None were seen on the pages fetched.
