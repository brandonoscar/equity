# Free public data sources for the West and Pacific (CA, OR, WA, ID, MT, WY, AK, HI): what exists, what the repo has, and what is missing

Method (2026-12-01). (1) Inventory of what the repo already holds: `config/**` files by state prefix and county FIPS (06, 41, 53, 16, 30, 56, 02, 15), `config/states/*.yaml`, `docs/gaps.md`, `docs/sources/*.md`, and the code adapters under `src/equity/adapters/`, since some sources are code adapters with no YAML. (2) Live probes from this sandbox: Socrata catalog API searches of 14 western portals, ArcGIS Online `sharing/rest/search` for about 60 western queries, and layer metadata, row counts and iteminfo for each candidate. (3) Web searches for state agency lists. Earlier repo research, which these notes do not repeat: `reports/Data source gap analysis.md`, `reports/More free judgment sources.md`, `reports/Recorder data records laws by state.md` with its notes `research_notes/Recorder data records laws by state/west.md`, `docs/sources/gap-states.md`, `docs/sources/blocked-alternatives.md`, `docs/sources/business-registry-sources.md` and `docs/sources/judgment-sources.md`. Wherever those documents already settled a source (built, blocked, or needing a legal read), these notes cite them and do not re-research it.

Two caveats. opendata.hawaii.gov (CKAN) redirected to an OpenGov status page during this session, so the HI state catalog could not be searched. piercecountywa.gov and hawaiipropertytax.com returned HTTP 403 to scripted requests. "Already in repo" means a config or a registered adapter exists. It does not mean the source is loaded or feeds a match run.

## Q1. Per state: which free sources exist in each category, and which are already in config/?

### Takeaway
The repo already covers parcels with owner names well in ID, MT and WY (statewide), in AK (5 boroughs), in OR (9 counties) and in WA (7 counties). It has HI's Honolulu owners through a code adapter, CA's FTB and CDTFA top-500 lists, LA County defaulted tax, LA City foreclosures and code cases, and OR's business registry and UCC. **Almost nothing exists for these 8 states in these categories:** recorded federal tax liens, mechanics liens, HOA liens, child-support liens, civil and small-claims judgments, notices of default and trustee sale, probate, and recorder deed or mortgage indexes. No free bulk source was found for any of them. The missing free sources found this session are mostly parcel-attribute substitutes and debt flags: the King County tax receivables file, Alameda County's homeowner exemption, mailing address and latest recorded document, Pierce County's tax-bill mailing address, Clark County WA sale price and excise number, the LA County 2026C auction list, and the CA DRE licensee file.

### Cited Findings

#### What the repo already has (inventory, read 2026-12-01)
- **CA:** parcels for LA (06037), Riverside (06065), San Bernardino (06071) and San Diego (06073), all without owner names, plus San Jose (Socrata). Debt and liens: `ca.ftb.top500_personal`, `ca.ftb.top500_corporate`, `ca.cdtfa.top500`, `ca.los_angeles.defaulted_tax` (TTC Secured Defaulted Tax Roll layer), `ca.sonoma.defaulted_tax` (Socrata bp8v-uax7, with redemption), `ca.los_angeles.registered_foreclosures` (LAHD 5nzp-isg9), LA code cases (open and closed), LAHD enforcement, violations, eviction notices and buyouts, `ca.san_diego.code_enforcement`, and SF DBI complaints and violations. Building permits from LA, SF, Sacramento, Marin and San Jose; business licences from LA, SF, Berkeley and Corona; unclaimed property from SCO and an Orange County copy; statewide zoning. — repo `config/liens/ca.*`, `config/counties/06*.yaml`, `config/person_lists/ca.*`, `config/licenses/ca.*`
- **OR:** parcels with owners for Deschutes, Jackson, Josephine, Klamath, Lane, Multnomah, Umatilla and Yamhill (Marion is configured without owners, by county policy). Also `or.jackson.latest_sales` (deeds), `or.sos.business` (data.oregon.gov tckn-sxa6), `or.sos.ucc` (snfi-f79b, Public Domain, monthly; it carries IRS and statutory liens), CCB, BCD, OLCC and notary licences, and Portland residential permits. — repo `config/counties/41*.yaml`, `config/liens/or.sos.ucc.yaml`, `config/business/or.yaml`
- **WA:** statewide parcels with no owner names (`config/states/wa.yaml`, WaTech Current_Parcels; its header says DRAFT, not installed). Counties with owners: Grant, Island, Kitsap (taxpayer table), Snohomish, Spokane, Thurston and Whatcom. Deeds: `wa.benton.sales_history`, `wa.grant.parcel_sales`. Debts: `wa.king.tax_foreclosure_parcels` (data.kingcounty.gov nx4x-daw6, Public Domain). Seattle code complaints, permits, rental registration and STRs; Tacoma code violations; Pierce permits. Licences: L&I contractors with principals (m8qx-ubtq + 4xk5-x9j6), DOH, BOA, LCB, DCYF, DOL, Seattle and Everett. — repo `config/counties/53*.yaml`, `config/liens/wa.*`, `config/licenses/wa.*`
- **ID:** `id.statewide.parcels`, the ITS "Public Idaho Parcels" layer with owners and mailing addresses, covering 13 of 44 counties, Ada among them with 217,038 rows (live count this session), and tagged `no_mailing_list` under Idaho Code 74-120. — repo `config/states/id.yaml`; live group-by count on [Public_Idaho_Parcels_ layer 7](https://services1.arcgis.com/CNPdEkvnGl65jCX8/arcgis/rest/services/Public_Idaho_Parcels_/FeatureServer/7)
- **MT:** `mt.statewide.parcels`, the Montana Cadastral Framework on the State Library's ArcGIS Online copy, with owner, mailing address and value. 921,278 rows, tagged `no_mailing_list` under MCA 2-6-1017. — repo `config/states/mt.yaml`
- **WY:** `wy.statewide.parcels`, the DOR layer republished by the Office of State Lands (all 23 counties, 373,048 rows, owner and mailing address). — repo `config/states/wy.yaml`
- **AK:** parcels with owners for Anchorage, Fairbanks North Star, Juneau, Kenai (redacted view) and Mat-Su. Also `ak.fairbanks_north_star.tax_foreclosures`, `ak.kenai_peninsula.land_sale`, and an `ak.doe.voter_file` code adapter. — repo `config/counties/02*.yaml`, `config/liens/ak.*`, `src/equity/adapters`
- **HI:** `hi.statewide.parcels` (TMK boundaries and zoning only) and Honolulu building permits. **`hi.honolulu.owners` is a registered code adapter** (`src/equity/adapters/hi/honolulu_owners.py`, commit 194d84b). It reads the HOLIS OWNALL and ASMTGIS tables. `docs/gaps.md` still shows HI as "zoning" only, so either gaps.md is stale or the adapter is not counted. — repo `src/equity/adapters/registry.py:65`, `docs/gaps.md`
- `docs/gaps.md` lists **no deeds or mortgages in any of the 8 states**, **no debt list** for HI, ID, MT, WA (as counted there) or WY, and a business registry only for OR. — [docs/gaps.md](../../docs/gaps.md)

#### Newly found or confirmed free sources NOT in config (candidates)
| State | Source | URL | Format | Names / addresses | Update | Cost | Blocker |
|---|---|---|---|---|---|---|---|
| WA (King) | **Real Property Tax Receivables** `dkna-i698`: billed vs paid amount per account, bill year, receivable type, senior-citizen flag; 2,995,322 rows. An earlier sweep counted 47,730 prior-year receivables on 7,796 accounts, $59.49M unpaid. | [data.kingcounty.gov/d/dkna-i698](https://data.kingcounty.gov/d/dkna-i698) | Socrata | No names; parcel account number only | Daily (data updated 2026-12-01) | Free, Public Domain | None. King has no owner names in the repo, so a parcel only gets a debtor name through a deed or another join. Prior sweep: [open_network_sweep.md](../Republished%20court%20judgment%20datasets/open_network_sweep.md) |
| WA (King) | Business Personal Property data `x48t-7chj`: billed and paid amounts per account | [data.kingcounty.gov/d/x48t-7chj](https://data.kingcounty.gov/d/x48t-7chj) | Socrata | No names | Daily | Free | No names; low value |
| WA (Pierce) | **Tax_Parcels** (PCWA_OpenData), 340,482 rows: `Delivery_Address`/`City_State`/`Zipcode` (tax-statement mailing address), `Business_Name`, land, improvement and taxable values, `Tax_Senior_Exemption`, use code | [Tax_Parcels FeatureServer/0](https://services2.arcgis.com/1UvBaQ5y1ubjUPmd/arcgis/rest/services/Tax_Parcels/FeatureServer/0) | ArcGIS | Mailing address and business name; no person names | Weekly (per layer description) | Free | licenseInfo only says "see provided hyperlinks for metadata and Terms of Use" (the terms were not read). The county's pipe-delimited weekly "Data Downloads" zips ([piercecountywa.gov/736](https://www.piercecountywa.gov/736/Data-Downloads)) returned HTTP 403 to curl here. Whether they carry taxpayer names is UNVERIFIED. |
| WA (Clark) | **Taxlots for Public Use** (ClarkWaGIS): `SaleDate`, `SaleAmount`, `SaleExcise` (REET affidavit no.), `MainOwnerID`, market and taxable values, `TaxAmount`, situs | [TaxlotsforPublicUse/FeatureServer/0](https://services2.arcgis.com/ylxwjFBdCPBzP16d/arcgis/rest/services/TaxlotsforPublicUse/FeatureServer/0) | ArcGIS | No owner names | Not stated (`PublishDt` field) | Free | No names |
| CA (Alameda) | **Alameda County Parcels**, 489,727 rows: `MailingAddress*`, `HOEX` (homeowners' exemption), `OTEX`, land and improvement values, **`LatestDocument_Prefix/Series/Date`** (last recorded document), situs | [Parcels FeatureServer/0](https://services5.arcgis.com/ROBnTHSNjoZ2Wm1P/arcgis/rest/services/Parcels/FeatureServer/0) | ArcGIS | Mailing address; no owner name | Not stated | Free | No licenseInfo; no names |
| CA (LA) | **2026C Tax Defaulted Parcels** (DPR_Admin, LA County org): `ITEM`, `AIN_1`, `MIN_BID`, legal description, property address; 164 rows | [2026C_Tax_Defaulted_Parcels/FeatureServer/0](https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/2026C_Tax_Defaulted_Parcels/FeatureServer/0) | ArcGIS | Address, no names | Per auction | Free | None seen. Small list; the existing `ca.los_angeles.defaulted_tax` uses a different layer (Secured Defaulted Tax Roll). |
| CA | **DRE Licensee List**: CurrList.zip (daily), MLO list (daily), broker associates (daily), new licensees (weekly), examinee list (weekly), all "free of charge in an Excel format" | [dre.ca.gov data files](https://dre.ca.gov/Licensees/ExamineeLicenseeListDataFiles.html); [CurrList.zip](https://secure.dre.ca.gov/datafile/CurrList.zip) | Bulk XLS/ZIP | Names; address of record per RE 776 (field list UNVERIFIED) | Daily / weekly | Free | Civil Code 1798.61(b) limits use of the **examinee** list. dre.ca.gov robots.txt disallows only /images, /files/db, /css and /js; robots for secure.dre.ca.gov was not checked. |
| CA | DIR Labor Commissioner **List of Port Trucking Companies with Outstanding Judgments** (Labor Code 2810.4): names, addresses, unpaid wages, judgments, tax liens; updated monthly by the 5th | [dir.ca.gov list](https://dir.ca.gov/DLSE/List_Port_Trucking_Companies_Outstanding_Judgments.html) | HTML (list format not parsed here) | Names and addresses | Monthly | Free | dir.ca.gov robots disallows `/*.html/` with a trailing slash only. The table did not appear in the static HTML (probably a linked file or script-rendered). Small, business debtors. |
| CA | DIR "Judgments Referred to the Judgment Enforcement Unit" | [dir.ca.gov JEU page](https://www.dir.ca.gov/dlse/Judgments-Referred-to-JEU.html) | HTML | Unknown (no table in static HTML) | — | Free | Content not machine-readable from static HTML; UNVERIFIED |
| CA (San Diego) | County OLSE Wage Theft Judgment Dashboard (Labor Commissioner San Diego office cases from 2017) | [sandiegocounty.gov OLSE](https://www.sandiegocounty.gov/content/sdc/OLSE/wage-claim-judgments.html) | Power BI | Employer names | Quarterly | Free | Dashboard only, no bulk |
| OR | Campaign Finance Penalty Notices `fku5-vh2b` | [data.oregon.gov/d/fku5-vh2b](https://data.oregon.gov/d/fku5-vh2b) | Socrata | Committee and person names | Updated 2026-11-16 | Free | Administrative penalties, not property debts; low value |
| OR | Foreclosure Avoidance Program Beneficiary Exemption Affidavits (2013–2026, e.g. `xyak-25e9`) | [data.oregon.gov/d/xyak-25e9](https://data.oregon.gov/d/xyak-25e9) | Socrata | Lenders only | Yearly | Free | Lists lenders exempt from mediation, not borrowers; not a foreclosure feed |
| HI (Honolulu) | HOLIS **OWNMLT** (263,347 rows: owner names, tax-bill address, `marstat`, `titledesc`) and **OWNINFO** (590,584 rows: combined OWNDAT+OWNMLT, `taxbillown`, owner type, CPR flag); tax year 2027 seen | [CadastralTables](https://services.arcgis.com/tNJpAOha4mODLkXz/arcgis/rest/services/CadastralTables/FeatureServer); [OWNINFO](https://services.arcgis.com/tNJpAOha4mODLkXz/arcgis/rest/services/OWNINFO/FeatureServer/0) | ArcGIS tables | Names and mailing addresses | Weekly | Free; licenseInfo is a no-warranty disclaimer, no use restriction | None. The repo already reads OWNALL and ASMTGIS. OWNMLT/OWNINFO would add marital status and title description (tenancy, e.g. tenancy by the entirety) |
| WY (Natrona) | Natrona County Ownership Data (City of Casper): OWN1/OWN2/ADDR1-3/TAXYR | [Natrona_County_Ownership_Data](https://services.arcgis.com/sF6mYFdZFl3Y1kjj/arcgis/rest/services/Natrona_County_Ownership_Data/FeatureServer/0) | ArcGIS | Names and addresses | — | Free | Redundant with `wy.statewide.parcels`; only useful for the roughly 11% of WY rows with blank owners (the first ~1,000 Natrona rows), per `config/states/wy.yaml` |

#### Per-category status by state (free sources; "repo" = already configured)
- **State tax liens / warrants.**
  - CA: FTB and CDTFA top-500 (repo). No EDD list was found. Port-trucking unpaid tax liens (DIR list above).
  - OR: DOR delinquent list (at least $50,000, ORS 305.806) is only shown inside Revenue Online, with no file — [gap-states.md](../../docs/sources/gap-states.md). OR UCC has IRS and statutory liens (repo).
  - WA: no DOR list any more. Warrants are filed with each county Superior Court — [gap-states.md](../../docs/sources/gap-states.md).
  - WY: DOR excise delinquent list is on Google Drive, whose robots.txt blocks it — [gap-states.md](../../docs/sources/gap-states.md).
  - ID, MT, AK, HI: no published list found here or in the 2026-11-26 sweep — [gap-states.md](../../docs/sources/gap-states.md).
- **Federal tax liens as recorded.** Only OR's UCC feed (repo) carries IRS liens in bulk. Everywhere else they sit in county recorder indexes, or in the state recorder in AK (DNR Recorder's Office) and HI (Bureau of Conveyances), and those are search-only or paid in bulk: AK 11 AAC 05.200 fees; HI BOC asks bulk users to email — [west.md](../Recorder%20data%20records%20laws%20by%20state/west.md); [Cornell 11 AAC 05.200](https://www.law.cornell.edu/regulations/alaska/11-AAC-05.200); [BOC search](https://bocdataext.hi.wcicloud.com/).
- **Mechanics, HOA and child-support liens.** No free bulk source was found in any of the 8 states. They are recorder documents, and no recorder index in these states is configured (gaps.md: 0 deeds or mortgages). **[No source found this session]**
- **Code, municipal and water liens.** The repo has LA, SF, San Diego, Seattle and Tacoma code cases or violations, not liens. Only stale or unrelated hits came up for Portland, Boise, Anchorage, Spokane and Oakland. West Sacramento has a small "Code Enforcement Violations" layer ([gis.cityofwestsacramento.org](https://gis.cityofwestsacramento.org/server/rest/services/code_enforcement/FeatureServer)). Multnomah's "SpecialAssessmentTaxDistricts" is districts, not liens ([layer](https://services5.arcgis.com/x7DNZL1YqNQVNykA/arcgis/rest/services/SpecialAssessmentTaxDistricts/FeatureServer)).
- **Civil money judgments, small claims and abstracts.** None free in bulk in the 8 states. CA's SOS JL1 judgment liens are a paid bulk order. WA's AOC dissemination policy charges fees and JIS-Link is paid. AK CourtView releases bulk at the director's discretion (Admin R. 37.8), and HI likewise (Rule 10.17). ID, MT and WY: none found — [judgment-sources.md](../../docs/sources/judgment-sources.md). Government-creditor substitutes are the CA DIR lists above.
- **Foreclosures, lis pendens, NOD and trustee sale.** Repo: LA City LAHD registered foreclosures, King tax-foreclosure parcels, Fairbanks tax foreclosures. A Socrata sweep found no lis pendens datasets ([catalog](https://api.us.socrata.com/api/catalog/v1?q=lis%20pendens&only=dataset)). No free NOD or NTS feed was found for CA, OR or WA (nonjudicial states). Notices appear only in newspaper legal notices and on vendor sites. **[No source found]**
- **Tax sales, delinquent and tax-defaulted property.**
  - Repo: LA TTC defaulted roll, Sonoma defaulted tax, King foreclosure, Fairbanks foreclosure, Kenai land sale.
  - New: King RP receivables (`dkna-i698`) and LA 2026C auction parcels.
  - Other CA counties publish PDF auction lists or use Bid4Assets (vendor), and `reports/Judgment equity data and tasks.md` lists "Surplus lists in PDF: CA counties" as missing.
- **Recorder deeds, mortgages, releases and sales files.**
  - Repo: Jackson OR latest sales, Benton WA and Grant WA sales.
  - King `EXTR_RPSale.csv` sits behind a click-through that states RCW 42.56.070(9) and asks the downloader to acknowledge the ban on commercial use of lists of individuals. It was confirmed live this session on [info.kingcounty.gov/assessor/DataDownload](https://info.kingcounty.gov/assessor/DataDownload/default.aspx), and the repo marks it "needs legal read" ([blocked-alternatives.md](../../docs/sources/blocked-alternatives.md)).
  - New name-free sale fields: Clark WA (`SaleDate`, `SaleAmount`, `SaleExcise`) and Alameda (`LatestDocument*`).
  - WA DOR offers no bulk REET affidavit file. Affidavits are filed with the county ([DOR REET forms](https://dor.wa.gov/get-form-or-publication/forms-subject/real-estate-excise-tax)).
- **Parcel owner rolls with owner names and mailing addresses.** See the inventory above. Still missing or blocked:
  - CA: every county's public layer drops owner names. San Bernardino's layer labels them "Protected Per CA Gov Code 7928.205" (repo `config/counties/06071.yaml`).
  - OR Metro (Washington and Clackamas counties) and Marion: names removed from the free data; paid RLIS ([gap-states.md](../../docs/sources/gap-states.md)). Live check: the RLIS "Taxlots (Public)" layers exist ([RLIS](https://services2.arcgis.com/McQ0OlIABe29rJJy/arcgis/rest/services/Taxlots_(Public)/FeatureServer)).
  - WA: King and Pierce have no names in their public layers.
  - HI: Hawaii, Maui and Kauai counties have no owner layer (only a county-owned-properties layer for Hawaii County, [layer](https://services1.arcgis.com/C2LPusZs5OXNGFDn/arcgis/rest/services/County_of_Hawai%CA%BBi_Properties_as_of_April_2025/FeatureServer/0)). hawaiipropertytax.com answered HTTP 403.
- **California owner-name substitutes.**
  - Homeowners' exemption flags: already mapped for San Bernardino (`HomeOwnerExemption`) and San Diego (`ownerocc`). Newly available in Alameda (`HOEX`).
  - Mailing address: Alameda.
  - Last recorded document number and date: Alameda, and San Diego's `docnmbr`/`docdate`, which the San Diego config notes as "not mapped".
  - Permit applicant and owner names: SF, LA, Sacramento, Marin and San Jose permits (repo).
  - Paid substitute: county secured rolls (LA $50, Sacramento free, others mostly under $500) — [gap-states.md](../../docs/sources/gap-states.md).
- **Business registries with officers.** OR (repo).
  - WA SOS extract retired (404).
  - WY $10,200 a year.
  - ID: $30 registration plus per-file fees.
  - MT sold under MCA 2-15-403.
  - CA: paid bulk.
  - AK: DataDome CAPTCHA.
  - HI: only a stale 2016 copy on data.honolulu.gov `9k54-ztb8`.
  - Source for all of these: [business-registry-sources.md](../../docs/sources/business-registry-sources.md).
  - WA L&I contractor principals are already configured (repo `config/licenses/wa.lni.contractors.yaml`).
- **UCC.** OR free (repo). ID $125 per file; CA, MT and others paid — [business-registry-sources.md](../../docs/sources/business-registry-sources.md).
- **Probate and estates.** No free bulk source in any of the 8 states. **[No source found]**
- **Identifiers (licences, phones).**
  - Repo: OR CCB, BCD, OLCC and notaries; WA L&I, DOH, BOA, LCB, DCYF and DOL; Seattle, Everett, LA, SF, Berkeley and Corona business licences.
  - Missing: CA DRE licensee file (free, daily). CA CSLB License Master, Personnel and Workers' Comp files are free on its portal but need a hand download (F5 WAF) — [blocked-alternatives.md](../../docs/sources/blocked-alternatives.md).
  - AK professional licences: commerce.alaska.gov sits behind DataDome — [business-registry-sources.md](../../docs/sources/business-registry-sources.md).
  - AK CFEC: a public permit database exists, but whether it carries names and addresses in bulk was not confirmed — [cfec.state.ak.us](https://cfec.state.ak.us).

### Inferences
- The West's free lien and judgment layer is thin, for structural reasons. Recorder indexes (where federal, mechanics, HOA and child-support liens, abstracts, NODs and NTSs sit) are search-only or paid in every one of the 8 states, and no recorder index is configured for any of them. Adding more parcel fields will not close this; it needs the records-request programme the repo already plans.
- The best free substitutes for missing owner names in CA and WA are **parcel-keyed fields that point at the recorded deed**: Alameda's latest document number, San Diego's `docnmbr`/`docdate`, and Clark WA's `SaleExcise`. Joined with the existing permit, licence and business-registry names, they give an "inferred owner" without touching the names the counties redacted.
- King `dkna-i698` is the largest debt list here by far (about 3M receivable rows). It is legally clean (Public Domain, robots allows `/resource/`). But it only becomes a person lead through a name, and the obvious King name source (EXTR_RPSale) is the one blocked by the RCW 42.56.070 acknowledgement.

### Gaps
- Pierce County Data Downloads contents (taxpayer names or not) and its Terms of Use: the host answered 403 to scripted requests. UNVERIFIED.
- DRE RE 776 field list (whether CurrList includes a mailing address) and robots.txt on secure.dre.ca.gov: not read.
- The DIR port-trucking and JEU list formats: the static HTML had no table, so the underlying file was not located.
- HI state catalog (opendata.hawaii.gov) could not be searched (OpenGov redirect). Owner data for Hawaii, Maui and Kauai counties: none found. Their qPublic/Schneider sites were not probed.
- No search covered AK borough foreclosure lists beyond Fairbanks (for example the Anchorage annual foreclosure list), ID county tax-deed lists (Ada, Canyon), MT county tax-deed lists, or CA county Treasurer auction lists other than LA. These are known to be PDF or vendor-hosted, but that is [UNVERIFIED] per county.

## Q2. Which missing sources are buildable now (free, no login, robots-allowed, bulk/API), and which are blocked and why?

### Takeaway
Seven are buildable now with the existing ArcGIS and Socrata adapters:
1. King RP receivables (`dkna-i698`)
2. Alameda County parcels (mailing address, HOEX, latest recorded document)
3. Pierce Tax_Parcels (mailing address, senior exemption)
4. Clark WA taxlots (sale price, REET number)
5. LA 2026C tax-defaulted parcels
6. Honolulu OWNMLT/OWNINFO extra fields
7. San Diego `docnmbr`/`docdate` (already in the layer, unmapped)

The CA DRE file is buildable as a bulk download once robots on its host is checked. The blocked sources are blocked by statute (CA, ID, MT, WA RCW 42.56.070), fee (WY, ID, MT, CA SOS, AK recorder), bot walls (AK DataDome, CSLB F5), robots (WY Drive, MT state host), app-only access (OR DOR), or by being request-only (HI BOC, all recorders, all courts).

### Cited Findings
- **Buildable (no login; robots allowed or not applicable on services.arcgis.com, whose /robots.txt returns 403, which the repo treats as "no rules, allowed" per RFC 9309):**
  - King `dkna-i698`, Socrata, Public Domain, `data.kingcounty.gov/robots.txt` allows /resource/ (Crawl-delay 1). Amounts are zero-padded cents in text. — [dataset](https://data.kingcounty.gov/d/dkna-i698); robots per `config/liens/wa.king.tax_foreclosure_parcels.yaml`; [open_network_sweep.md](../Republished%20court%20judgment%20datasets/open_network_sweep.md)
  - Alameda County Parcels, 489,727 rows; iteminfo has a description and no licence or restriction — [iteminfo](https://services5.arcgis.com/ROBnTHSNjoZ2Wm1P/arcgis/rest/services/Parcels/FeatureServer/info/iteminfo)
  - Pierce Tax_Parcels, 340,482 rows. The licence points to unread Terms of Use, so read them before building — [layer](https://services2.arcgis.com/1UvBaQ5y1ubjUPmd/arcgis/rest/services/Tax_Parcels/FeatureServer/0)
  - Clark WA TaxlotsforPublicUse — [layer](https://services2.arcgis.com/ylxwjFBdCPBzP16d/arcgis/rest/services/TaxlotsforPublicUse/FeatureServer/0)
  - LA County 2026C Tax Defaulted Parcels, 164 rows — [layer](https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/2026C_Tax_Defaulted_Parcels/FeatureServer/0)
  - Honolulu OWNINFO and OWNMLT; licenseInfo is a disclaimer with no restriction — [OWNINFO iteminfo](https://services.arcgis.com/tNJpAOha4mODLkXz/arcgis/rest/services/OWNINFO/FeatureServer/info/iteminfo)
  - CA DRE Licensee List, "free of charge"; dre.ca.gov robots allows the page — [DRE](https://dre.ca.gov/Licensees/ExamineeLicenseeListDataFiles.html)
- **Blocked or conditional:**
  - **King EXTR_RPSale and the other assessor extracts.** A mandatory acknowledgement of RCW 42.56.070(9) and of liability for commercial use — [King data download](https://info.kingcounty.gov/assessor/DataDownload/default.aspx). Status "needs legal read" — [blocked-alternatives.md](../../docs/sources/blocked-alternatives.md).
  - **WA statewide parcels.** Public version has no owners; owner names exist only in a state-internal version — repo `config/states/wa.yaml`.
  - **CA county owner names.** Redacted by every county layer found; paid secured rolls — [gap-states.md](../../docs/sources/gap-states.md); repo `config/counties/06071.yaml`.
  - **OR DOR delinquent list.** Only in the Revenue Online app — [gap-states.md](../../docs/sources/gap-states.md).
  - **WY DOR excise delinquents.** Google Drive, whose robots disallows downloads — [gap-states.md](../../docs/sources/gap-states.md).
  - **WY SOS business database.** Signed agreement, $10,200 a year — [business-registry-sources.md](../../docs/sources/business-registry-sources.md).
  - **ID SOS and UCC.** $125 per file; MT SOS sold under MCA 2-15-403; CA SOS bulk paid; WA SOS extract 404; AK corporations behind a DataDome CAPTCHA — [business-registry-sources.md](../../docs/sources/business-registry-sources.md).
  - **CA CSLB.** Free portal files, but an F5 WAF rejects scripted postbacks, so a hand download is needed — [blocked-alternatives.md](../../docs/sources/blocked-alternatives.md).
  - **CA SCO unclaimed property.** Cloudflare (the Orange County copy is used instead) — [blocked-alternatives.md](../../docs/sources/blocked-alternatives.md).
  - **Recorders.** AK statewide bulk is a paid product under 11 AAC 05.200. HI BOC asks bulk users to contact staff. CA recorders charge board-set fees under Gov. Code 27366, and *CPRR v. Alameda* (2019) upheld indirect-cost fees. WA customized service charge under RCW 42.56.120(3); OR ORS 192.324(4)(a) — [west.md](../Recorder%20data%20records%20laws%20by%20state/west.md).
  - **Courts.** WA JIS-Link paid; CA no bulk; AK and HI at the administrative director's discretion — [judgment-sources.md](../../docs/sources/judgment-sources.md).
  - **Hawaii statewide GIS.** TMKs only; the county assessment tables are the owner source — repo `config/states/hi.yaml`.
  - **Mat-Su AK.** Licence says internal use only, no transfer to third parties; Kenai owner fields are partly removed at landowners' request — [gap-states.md](../../docs/sources/gap-states.md); repo `config/counties/02122.yaml`.
  - **Marion OR.** The open-data view says ownership is "removed and a written request must be made"; the repo deliberately does not map the owner fields of the other public layer — repo `config/counties/41047.yaml`.
  - **Riverside CA.** The OpenData copy omits owner columns, and the repo removed the owner mapping from the map-service copy — repo `config/counties/06065.yaml`.

### Inferences
- Build order by value and risk:
  1. King `dkna-i698`: biggest debt list, Public Domain.
  2. Alameda and San Diego deed-pointer and HOEX fields: CA owner substitutes.
  3. Pierce mailing address, after reading its Terms of Use.
  4. Clark WA sales.
  5. LA 2026C auction.
  6. DRE licensee file.
  7. Honolulu OWNMLT tenancy fields.
- Pierce's `Delivery_Address` and Alameda's `MailingAddress` are addresses without names. Under WA's RCW 42.56.070(8), an address list without names is probably not a "list of individuals", but that is an inference; the AGO 2019 No. 3 reasoning concerns names. Using them to contact owners for profit is the very use the statute and the King disclaimer target, so the existing WA legal read should cover them too.

### Gaps
- Pierce Terms of Use text, and Clark WA's terms (no iteminfo read).
- Whether the LA 2026C layer is refreshed for each auction or replaced by a new item each time. A new item per auction would mean new configs.

## Q3. State-specific limits (CA owner-name and address redaction, WA RCW 42.56.070, MT cadastral robots, ID, HI, AK, OR, WY)

### Takeaway
Use restrictions bind in **WA** (no lists of individuals for commercial purposes), **ID** (Idaho Code 74-120: no mailing or telephone lists) and **MT** (MCA 2-6-1017: no distribution lists). **CA** blocks by redacting owner names in public data, not by a use ban. **AK and HI** block by fees and request-only bulk at single statewide recorders. **OR and WY** block by app-only or paid publishing and, in OR, by Metro and Marion owner removals. None of the 8 states has a residency restriction.

### Cited Findings
- **Washington.**
  - RCW 42.56.070(8) (formerly (9)) does not authorize agencies to give, sell or provide access to lists of individuals requested for commercial purposes. AGO 2019 No. 3 applies this to sortable electronic records and calls an alphabetical list of property owners a "list of individuals" — [RCW 42.56.070](https://lawfilesext.leg.wa.gov/Law/RCW/RCW%20%2042%20%20TITLE/RCW%20%2042%20.%2056%20%20CHAPTER/RCW%20%2042%20.%2056%20.070.htm); [AGO 2019 No. 3](https://www.atg.wa.gov/ago-opinions/listings-taxable-property-lists-names-individuals-requested-commercial-purpose).
  - King's download page makes the downloader acknowledge that "commercial purposes" includes "communicating with the individual(s) named in the record for the purpose of facilitating profit-expecting activity" (confirmed live 2026-12-01) — [King Assessor data download](https://info.kingcounty.gov/assessor/DataDownload/default.aspx).
  - Repo guidance: "Use a vendor license, not county lists" — [gap-states.md](../../docs/sources/gap-states.md).
- **California.**
  - The San Bernardino layer's owner field reads "Protected Per CA Gov Code 7928.205" on every row. LA, SanGIS and Riverside OpenData omit owner names — repo `config/counties/06071.yaml`, `06037.yaml`, `06073.yaml`, `06065.yaml`.
  - The prior research marks § 7928.205 (former 6254.21, protection of officials' home addresses) as [UNVERIFIED] — [west.md](../Recorder%20data%20records%20laws%20by%20state/west.md).
  - No commercial-use bar was found in the CPRA. Recorder copy fees are board-set under Gov. Code 27366 — [west.md](../Recorder%20data%20records%20laws%20by%20state/west.md).
  - DRE: Civil Code 1798.61(b) limits use of the examinee list — [DRE](https://dre.ca.gov/Licensees/ExamineeLicenseeListDataFiles.html).
- **Montana.** MCA 2-6-1017 bars agencies from distributing or selling distribution lists without consent. The ArcGIS Online item's licence quotes it, and the repo tags the layer `no_mailing_list`. gisservice.mt.gov robots.txt disallows `/arcgis/*`, so the repo reads the State Library's services.arcgis.com copy — repo `config/states/mt.yaml`; [AGOL item](https://www.arcgis.com/home/item.html?id=f161a98b347b4cf29d371a6d7697912a).
- **Idaho.** Idaho Code 74-120: a list of persons prepared by a county may not be used as a mailing or telephone list. Quoted in the Public Idaho Parcels licence; repo tag `no_mailing_list` — repo `config/states/id.yaml`; [Idaho Code 74-120](https://legislature.idaho.gov/statutesrules/idstat/Title74/T74CH1/SECT74-120/).
- **Hawaii.**
  - The statewide TMK layer has no owner or value fields. Honolulu HOLIS publishes owners weekly with only a no-warranty disclaimer — repo `config/states/hi.yaml`; [OWNINFO iteminfo](https://services.arcgis.com/tNJpAOha4mODLkXz/arcgis/rest/services/OWNINFO/FeatureServer/info/iteminfo).
  - Bureau of Conveyances bulk is by contact; the Judiciary releases bulk at the administrative director's discretion (Rule 10.17) — [BOC](https://bocdataext.hi.wcicloud.com/); [judgment-sources.md](../../docs/sources/judgment-sources.md).
- **Alaska.**
  - The statewide Recorder's Office (DNR) sells daily document images and data under 11 AAC 05.200, with no fee waiver even for agencies — [Cornell 11 AAC 05.200](https://www.law.cornell.edu/regulations/alaska/11-AAC-05.200).
  - commerce.alaska.gov (corporations, licences) answers with a DataDome CAPTCHA — [business-registry-sources.md](../../docs/sources/business-registry-sources.md).
  - Mat-Su licence: internal use only — [gap-states.md](../../docs/sources/gap-states.md).
  - Courts: Admin R. 37.8, bulk at the director's discretion — [judgment-sources.md](../../docs/sources/judgment-sources.md).
- **Oregon.** No commercial-use bar was found in the Public Records Law. ORS 192.324(4)(a) allows charges for compiling or tailoring. The Metro and Marion owner removals are county policy — [west.md](../Recorder%20data%20records%20laws%20by%20state/west.md); [gap-states.md](../../docs/sources/gap-states.md).
- **Wyoming.** The statewide parcel service carries no licence. The DOR State Parcel Viewer's click-through disclaimer could not be read (host blocked), so any conditions in it are UNVERIFIED — repo `config/states/wy.yaml`.

### Inferences
- For outreach, the WA, ID and MT owner-name sources are usable for **matching and analysis** under internal-use constraints. Turning them into mailing or contact lists is the act each statute targets. The repo's `no_mailing_list` tags (ID, MT) and the pending WA legal read are the right controls. WA's county owner layers already loaded (Grant, Island, Kitsap, Snohomish, Spokane, Thurston, Whatcom) fall under the same RCW 42.56.070 question as King, even though they carry no click-through.
- California's barrier is the absence of names, not a ban on using them. Name-free parcel fields (HOEX, mailing address, last document number) plus permit and licence names are lawful substitutes. Buying the secured roll (LA $50) is the cheapest complete fix, but it needs owner approval under the "free only" brief.

### Gaps
- Primary text of CA Gov. Code 7928.205 (and whether it, or county policy, drives the blanket redaction): not read this session.
- Whether the RCW 42.56.070 bar reaches name-free address lists such as Pierce's `Delivery_Address`: no source found.
- The text of WY DOR's State Parcel Viewer disclaimer, and the Pierce County GIS Terms of Use: not read.
