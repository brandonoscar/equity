# Alternatives for blocked and unbuilt sources

Checked 2026-11-25, item by item, against the blocked/unbuilt audit of the research reports.
Each row says what was found through a different allowed channel (another official
publisher, a different dataset covering the same need, or a free keyless API) and whether it
is now built. Rules applied: no login, account, key, token, CAPTCHA, payment or signed
agreement; robots.txt as read by the project's own client (`equity.adapters.http`, which
honours `*` wildcards); no working around Cloudflare, Akamai, Imperva, F5 or other bot
protection. "Proxy-blocked here" means this environment's egress proxy refused or dropped
the connection, not the site. Items that other helpers are building (court ECF RSS, Fulton
GA, LA LAHD, Cincinnati, Louisville, land banks, NYSDOT, NY ABO, Oregon UCC, LA County
defaulted roll, Maricopa layer 0, NYC DOB legacy permits, Boulder voter file, and the federal
list) are not repeated here.

Internal use only, no redistribution: where a source carries a use limit it is recorded in
`use_restrictions` (shown as `RESTRICTED[...]` in the source row) and in the terms summary.

## Built in this pass

| source_id | What it gives | Rows (approx.) | Alternative for |
|---|---|---|---|
| `in.dlgf.sales_disclosures` | Indiana sales disclosure forms, statewide, July 2008 to this week: seller and buyer names and addresses, parcels, price, land-contract / sheriff-sale / quitclaim / foreclosure flags (STATS Indiana zips; new adapter `equity.adapters.indiana_sdf`) | ~3.5M forms (about 150K-270K a year) | Indiana SDF (host now reachable); recorder deed indexes; voter-file substitute for IN (buyer addresses) |
| `fl.fwc.recreational_licenses` | Every current Florida hunting and fishing license: holder name, street, city, ZIP (phone, email, age in the raw row) | ~4M license rows (712 MB; one row per license held) | FL voter file (request-only); the voter report's "hunting and fishing licenses" substitute |
| `fl.fwc.commercial_licenses` | Florida commercial fishing and dealer licenses (14 files) with holder and mailing address | ~20K | same |
| `md.mhic.guaranty_fund_awards` | Maryland Home Improvement Commission disciplinary actions FY2009-FY2025, mostly Guaranty Fund awards (contractor owes the Fund; amount parsed from the text) | ~1,500 | NJ LFCP / OH LFCP / NV NSCB recovery-fund payouts |
| `la.ebr.building_permits` | East Baton Rouge permits with owner, applicant and contractor names, site address | 145K | Building permits (EBR 7fq7-8j7r) |
| `il.chicago.building_permits` | Chicago permits with up to 15 contacts (owners, applicants, trades) and city/ZIP | 854K | Building permits (Chicago) |
| `tx.austin.construction_permits` | Austin permits with contractor and applicant names and addresses (no owner names) | 2.39M | Building permits (Austin) |
| `wa.seattle.building_permits` | Seattle permits that name the contractor company | 32K | Building permits (Seattle); tagged `no_commercial_name_address_lists` |
| `il.ptax.transfers` (extended) | Co-buyers and co-sellers on Illinois transfer declarations, joined from dwt7-rycp and rzbz-mw8b | +2.38M names | IL PTAX additional buyer/seller sets |

Adapter changes that made these possible: config/liens `link_from.all` (one partition per
file listed on an index page, keyed by the period in the file name), `amount_in_text` (the
first dollar figure inside a text column), Socrata `enrich` (all matching rows of a companion
dataset, joined) and `use_restrictions` for lien configs.

## Every blocked item

| Item | Alternative found | Status | Notes |
|---|---|---|---|
| CourtListener bulk dockets | Licence resolved 2026-12-01: the Bulk Legal Data page (https://wiki.free.law/c/courtlistener/help/api/bulk-data/bulk-legal-data, section Copyright) says "Our bulk data files are free of known copyright restrictions" under the Creative Commons Public Domain Mark 1.0 | built (`us.courtlistener.dockets`) | Full case names for the dockets of the FJC IDB money judgments (see judgment-sources.md). The CC BY-ND footer covers site content "except where" noted, and the bulk page notes the mark; www.courtlistener.com/terms/ still answers 403 |
| Harris County TX Clerk foreclosure notices (FRCL_R.aspx) | None (no open-data or ArcGIS copy found) | not available | Existing `tx.harris.delinquent_taxes`, `tx.harris.tax_judgments` cover the tax side only |
| Statewide public-notice sites (PNRC, FL 50.0211) | None | not available | Search portals, no bulk file |
| Detroit DAH blight archive (629,962 tickets) | The current DAH layer on services2.arcgis.com already holds 915,638 tickets back to 2004 | built (`mi.detroit.blight_judgments`) | The opengis.detroitmi.gov archive service now answers 404 "Service not found" |
| Franklin OH Municipal Court eviction CSVs | Host now reachable (monthly CSVs with tenant and landlord names and addresses) | not available | robots.txt `Disallow: /storage/shared/*` covers the CSVs; not used. Re-checked 2026-12-14: 13 monthly CSVs listed, still disallowed |
| Dallas County JP eviction list | None | not available | The page now answers 404 |
| MD District Court eviction data (mvqb-b4hf) | Host now reachable (814,426 rows) | not built | No party names: case number, tenant city/ZIP, event dates only |
| Shelby County TN eviction cases (Data Midsouth, 271,472 cases) | Checked 2026-12-11 | not available | robots.txt disallows `/api/` and `/explore/download` for all agents; not used (docs/sources/evictions.md) |
| Eviction Lab tracking and tract files | Checked 2026-12-11 | not available | Aggregates only; evictionlab.org answers this project's client with a CloudFront 403 (not worked around) |
| MI EGLE perfected environmental liens | None | not available | Rechecked 2026-12-15 (P36): www.michigan.gov answers Akamai "Access Denied" 403 to the project's agent on /robots.txt and on the RRD perfected lien list page; not worked around |
| Iowa DNR environmental (UST) liens | PDF reachable (www.iowadnr.gov/media/8397, 'Updated 10/23/2026') | built (`ia.dnr.ust_liens`) | P36, 2026-12-15: 3 liens; wrapped cells read as one pdf_blocks block per row (config/liens/ia.dnr.ust_liens.yaml) |
| WI DNR contamination liens | Not found as a list | not available | |
| Maine transfer tax declarations (Maine Tax Portal public search) | None | not available | Checked 2026-12-23: revenue.maine.gov/robots.txt disallows all paths; the older lookup on portal.maine.gov answers an Imperva 403 |
| Wisconsin DOR delinquent taxpayer list (19,349 shown) | None | not available | Checked 2026-12-23: the page reads it from ww2.revenue.wi.gov, whose robots.txt disallows the path |
| Illinois State Tax Lien Registry | None free | not used | Checked 2026-12-23: the free search takes a name or a lien number; the full list is a $500 subscription |
| SC DOR top delinquent taxpayers | The list is served by MyDORWAY (mydorway.dor.sc.gov) | bot wall | dor.sc.gov itself is reachable and says every listed taxpayer has a filed lien. Re-checked 2026-12-14 from outside the cloud proxy: F5 bot-defense cookie check with hCaptcha, so not used |
| NY court landlord-tenant XML (ww2.nycourts.gov) | None | not available | Redirects to www.nycourts.gov, Cloudflare challenge |
| NJ Lawyers' Fund (LFCP) payouts | None | not available | njcourts.gov serves an Imperva "Pardon Our Interruption" challenge |
| OH LFCP reimbursements | Page reachable | not built | The reimbursements page carries no per-claim table |
| MD MHIC Guaranty Fund awards | Yearly disciplinary pages on labor.maryland.gov | built (`md.mhic.guaranty_fund_awards`) | robots allows /license/; Content-Signal ai-train=no, ai-input=no (parsed deterministically) |
| NV NSCB Recovery Fund awards | PDFs are press releases | not built | Counts and a few names in prose, no table |
| TX abstract-of-judgment indexes (Tarrant, Fort Bend), OH certificates of judgment (Franklin), PA prothonotaries, FL clerks (Pinellas, Orange, Duval) | None free | needs request | Records requests or sold extracts |
| Georgia GSCCCA lien index | None | needs request (paid) | |
| Santa Clara civil index, MD District Court judgments ($2,775), MN bulk, CT bulk civil, IN IOCS | None | needs request (fee / licence) | |
| Probate indexes | None | not available | No bulk anywhere checked |
| Bankruptcy claims registers (Kroll, Epiq, Stretto) | None | not available | robots / 403 |
| Bankruptcy RSS disallowed by robots (pamb, mdb, canb, arwb, areb, kyeb, utb, wawb, nmb, wiwb) | None | not available | robots.txt |
| King County WA sales file EXTR_RPSale.csv | None without the RCW 42.56.070(9) acknowledgement | needs legal read | Unchanged (reports/Legal reads needed.md) |
| Broward FL official-records FTP; Pasco subscription | None | needs request (subscription) | Broward's index-files page (broward.org) answers a Cloudflare managed challenge (2026-12-14), so not used |
| Other FL clerks' free subscriber files | Hillsborough's publicrec site also publishes a daily "Money in Escrow" (foreclosure sale surplus) PDF and a tax-deed claim workbook | not built | Hillsborough OR, civil and garnishment files are already built; the escrow PDF wraps case captions across lines |
| IL PTAX additional buyers (dwt7-rycp) and sellers (rzbz-mw8b) | Hosts now reachable (1,274,547 and 1,105,502 names, Public Domain) | built (joined into `il.ptax.transfers`) | New Socrata `enrich` in config/liens: every co-buyer and co-seller becomes a grantee / grantor on the declaration's DEED |
| IL PTAX Cook/Chicago forms (vbnw-q5s8) | Reachable | not built | Form flags and amounts, no names |
| Cook Recorder 2011-15 mortgages / foreclosures (33fu-uwca, myuk-usmm, 4f2q-h3b7) | Reachable | not built | PIN, document type and amount, no party names; 2015 and older |
| CT real estate sales 5mzw-sjtu | Reachable | not built | No names; `ct.cama.sales` already carries grantor and grantee |
| Indiana SDF (STATS Indiana) | Host now reachable | built (`in.dlgf.sales_disclosures`) | Tagged `no_commercial_name_address_lists` (IC 5-14-3-3(f)), as `in.statewide.parcels` |
| WI RETR | `wi.revenue.retr` | loaded | The historical files open in a guest session of My Tax Account, no login (checked 2026-12-23) |
| Wake County NC real estate data file | None | not available | services.wake.gov answers 403 |
| Mechanic's liens as a separate type | None | not available | FL LN code not separable |
| Building permits: East Baton Rouge 7fq7-8j7r | Socrata, Public Domain | built (`la.ebr.building_permits`) | Owner tied to the site address (no parcel id) |
| Building permits: Collin County 82ee-gbj5 | None needed | **built** | `tx.collin.cad_building_permits`, 117,576 permits in the lake (built by the GitHub Actions lake job, which this proxy does not limit). The host sits behind Imperva, which refused a TLS handshake from a non-cloud connection on 2026-12-14 |
| Building permits: Chicago, Austin, Seattle | Socrata portals | built (`il.chicago.building_permits`, `tx.austin.construction_permits`, `wa.seattle.building_permits`) | Chicago PINs are 10-digit block PINs, Austin TCAD ids mixed, so no parcel links |
| Recorder records-request pilot (FL, NY, TX Tarrant, GA, MD, NC Wake, WV Harrison, IA ICRA, ID Ada, CT, NV, WY, OH, PA; HI BOC) | None | needs request | |
| Tennessee "Property Boundaries Public Use" owners | Four county owner layers are already loaded (Davidson, Hamilton, Rutherford, Washington) | not available beyond those | Shelby: Cloudflare challenge; Knox (KGIS): 401 login; Williamson and Clarksville GIS proxy-blocked here |
| Clark County NV owner roll | None | needs request (sold) | No free owner layer in ArcGIS Online search |
| SanGIS owner names | None official | not available | Only private republications carry names |
| California counties' owner names | None | not available | Redacted by the counties |
| NJ owner names (Daniel's Law) | None | not available | Masked by law |
| Montana statewide cadastral | Same layer on services.arcgis.com | built earlier (`mt.statewide.parcels`) | robots on the state host only |
| NM statewide parcels (token), TN owner layers (token), KY statewide (agencies) | County layers (other helpers) | not available statewide | |
| Ohio SWVF voter file | None | built, waiting on file | All ohiosos.gov hosts still "Website Maintenance" 403 |
| FL voter file (request) | FWC hunting/fishing license holders: current name and address | built (`fl.fwc.recreational_licenses`, `fl.fwc.commercial_licenses`) | No use restriction on the FWC page |
| MI, CO, WI, AR, MS, AK, DC voter files (request/delivery) | None new (existing license and parcel layers remain the substitutes) | needs request | Hunting/fishing lists in these states are shielded or not published |
| TX, ID, NJ, RI, SC, IN conditional voter files | IN: `in.dlgf.sales_disclosures` (buyer and seller addresses); TX: the existing TX license lists | built (IN, partial substitute) | ID, NJ, RI, SC: none new |
| CA SCO unclaimed property and estates of deceased owners | `ca.orange_county.unclaimed_property` (7M-row county copy, already built); city stale-check lists (Roseville vtyn-52t8, 3,768 names; Marin er4x-svwp, 97) | not built (the city lists) | SCO download still behind Cloudflare. The city lists publish names only, no address; person lists must carry addresses (tests/adapters/test_person_lists.py), so they were left out |
| TX Comptroller unclaimed property | City of Austin unclaimed property (h3i4-5e5v, 47,822 last/first names) | not built | Names only, no address or amount (same reason); statewide file still email request |
| NY OSC owner-name file | None | needs request | |
| OH remaining county unclaimed-funds notices | None | not available | com.ohio.gov index still 404 |
| NC AOC unclaimed PDFs; PA Bulletin notices | None | not available | 403 / robots `Disallow: /` |
| MD, MA, NJ full, OH full, RI, KY, FL, VA, WV, DC, CT, GA, SC, AL, MS, TN, MI, IN, AK, ND, WY, CO, OR, AR, KS, HI, NM, MT unclaimed files | None free | needs request / fee | Ramsey County MN lists (ea8s-irrm, t2fe-qrnd) exist but robots.txt disallows /resource/ |
| WA, MN, IL, DE, UT, ID, IA, LA, NV, AZ, NE, SD unclaimed | None | not available | Barred or search-only |
| FAA aircraft registry, USPTO, ATF FFL, OSHA, DOL WHD, FJC IDB, FCC ULS | None | built, waiting on file | Each official channel needs a key or sits behind Akamai / AWS WAF / robots; no other official publisher found. Rechecked 2026-12-15: FAA robots.txt now readable, the zip and download page still Akamai 403; USPTO ODP /ui/ file route still the portal HTML ("Error from cloudfront") |
| USCG vessel documentation (owners) | None | not available | 2026-12-15: the MVUS vessel file (with owners) on www.dco.uscg.mil is behind an Akamai 403 (robots.txt included); the free PSIX web service on cgmix.uscg.mil carries no owner names (Privacy Act; ownership is an NVDC certified-copy request) |
| FMCSA licensing and insurance | Motus "All With History" datasets on data.transportation.gov | built (`us.fmcsa.licensing_insurance`) | The legacy L&I datasets stopped refreshing on 2026-05-14 |
| GSA Auctions | None | not available | api.data.gov key (DEMO_KEY is still a key) |
| BLM sale parcels, BOEM lease owners, MT DNRC leases | BOEM lease-owner files reachable on data.boem.gov | not built | Company names only, low value for locating people |
| HMDA LAR, Freddie PMMS | Reachable | not built | No names (not people data) |
| Business registries blocked (OH, AK, NV, VT, VA, WA, FL Sunbiz, MD, KY, MN, WY, GA, TX, NC, OK, ND, WI, SD, WV, LA, NE, MT, AR, AZ, NJ, CA, DE, MS, ME, TN, MI, IL, NH, IN, MA) | No state open-data copy found (Socrata catalog search); existing city business-licence and tax lists remain the partial substitute | not available | Ohio SOS still in Cloudflare maintenance; FL Sunbiz SFTP needs the published login (legal read) |
| GLEIF golden copy | CC0 confirmed on gleif.org (open data page); api.gleif.org free, no key: 366,254 US LEIs | not built | Needs a JSON:API adapter or streaming the 488 MB golden-copy zip; next step |
| Boston licence data (robots), AZ ROC (Cloudflare), NC contractors (robots), NC real estate (403) | None | not available | |
| CA CSLB full licence file ($235) | CSLB's Public Data Portal offers the License Master, Personnel and Workers' Comp files free ("There is no charge for this service") | built (`ca.cslb.license_master`; `ca.cslb.personnel`: each person's titles, classes and association dates as dated roles on the licence's `CA-CSLB:` business; workers' comp not yet) | 2026-12-15: the CSV link's target (DownLoadFile.ashx) answers a plain GET; from this network both responses stop after 150 s mid-file (personnel: 26.8 MB, 113,612 complete rows, licences 8 to 775228), so the configs refuse a partial file (`complete_rows`) |
| FL FWC hunting/fishing licence holders | myfwc.com public-record files | built (`fl.fwc.recreational_licenses`, `fl.fwc.commercial_licenses`) | |
| Surplus-funds PDFs (Gwinnett excess funds, Wise TX, Hillsborough tax deed) | Pages reachable; no machine-readable list linked (Gwinnett and Wise), Hillsborough claim workbook dated 2023 | not built | Per-county extractors still needed |
| TX district clerk excess proceeds lists, more counties (checked 2026-12-15; Harris, Tarrant, Travis and Bexar checked before) | Tom Green, Young (hosted on newtools.cira.state.tx.us) and Matagorda: free PDFs, robots.txt 404 (no rules) | built (`tx.tom_green.excess_funds`, `tx.young.excess_proceeds`, `tx.matagorda.excess_proceeds`) | Ector built 2026-12-29 (`tx.ector.excess_proceeds`): the county moved to ectorcountytx.gov, whose robots.txt allows the file; the old site (co.ector.tx.us) barred Claude. Not built: Wise and Denton (co.wise.tx.us and dentoncounty.gov robots.txt name ClaudeBot and Claude-SearchBot), Hockley (the current 'Excess Proceeds 2026' PDF is a scan with no text layer; the text list is dated 2022) |
| TX tax sale excess proceeds: Harris, Tarrant, Travis, Bexar (checked 2026-12-15, after Dallas and Fort Bend were built) | None published | needs request / not available | Harris (hcdistrictclerk.com Accounting page, `#taxSale`) and Travis (traviscountytx.gov District Clerk Court Registry page) both say a listing of excess proceeds held in the registry is sent on email request, "subject to applicable fees"; no list on Harris's Public Reports or Public Datasets pages. Tarrant's District Clerk pages (Civil/Tax, Online Resources; robots.txt `Crawl-delay: 30`, obeyed) link no list, only the law library's excess funds motion form. Bexar: www.bexar.org answered a Cloudflare managed challenge (429, `cf-mitigated: challenge`) to a plain GET; not retried past it, not used |
| OK county treasurers' June resale and resale excess lists on oktaxrolls.com (checked 2026-12-23) | Public PDF, Word and text files on each county's page; no login or CAPTCHA | held, owner decides | robots.txt allows the county pages and uploaded files, but its comment says tax-roll records "must not be crawled or collected in bulk"; no terms of use found (the 'Legal information' link is a 404). Configs `ok.county_treasurers.tax_resale` and `ok.county_treasurers.resale_excess` are `enabled: false`; make no request to the site until the owner rules |
| Caldwell County TX foreclosure notices (caldwellcounty.texas.gov, about 650 notices; checked 2026-12-23) | Public PDFs (the two opened are scans); robots.txt allows | held, owner decides | The site allows personal, non-commercial use and any use the Texas Public Information Act permits, and bars harvesting personal information for solicitation |
| Noble, Stephens, Cimarron and Lincoln County OK sheriff sale pages (SheriffWebsites.com; checked 2026-12-23) | Public pages; robots.txt allows | held, owner decides | The terms bar reproduction without written consent and allow personal, non-commercial use only |
| Limestone County TX trustee sale list; Johnson County TX constable sale page (checked 2026-12-23) | Limestone: public page. Johnson: HTTP 403 | not usable | Limestone prints a surname and file number only; Johnson refuses the declared user agent |
| Fort Bend County TX monthly foreclosure notice lists (county clerk; checked 2026-12-23) | Public monthly PDFs, scanned with an unreliable text layer; robots.txt allows | held, owner decides | The Disclaimers page allows copying for personal or informational use; reproducing for any commercial purpose needs written permission. `tx.fort_bend.constable_sales` and `tx.fort_bend.excess_proceeds` come from the same county, so check them against these terms too |
| Collin County TX constable sale notices (checked 2026-12-23) | 12 PDF notices; terms are accuracy disclaimers only; no robots.txt (404) | not built | Precinct 1 sample is a scan with no text; the Precinct 3 notice opened has text but was for a January 2026 sale |
| Parker County TX constable sale page; Dallas County TX foreclosure lists (checked 2026-12-23) | Parker: public page. Dallas: robots.txt disallows | not usable | Parker's newest notice is the June 2026 sale |
| Tulsa County OK sheriff foreclosure list (tinstar.io/reports; checked 2026-12-23) | The Sheriff links the vendor's public report page; no robots.txt or terms found | held, owner decides | The page reads the app's internal case API, not a published feed; no data was requested |
| Tulsa and Oklahoma City OK code enforcement and lien data (checked 2026-12-23) | Tulsa's open data portal has 28 datasets; its nuisance case file (67,830 rows) prints case number, dates and outcome only. data.okc.gov lists nothing readable without a browser | not usable | No address, owner or parcel in the Tulsa file; the city gives lien records on request only |
| TX tax sale lists of the Perdue Brandon law firm, pbfcm.com (checked 2026-12-23) | PDF per county for the next first-Tuesday sale; about 10 counties live at a time | not used | robots.txt 404, no CAPTCHA, but the Terms of Use in www.pbfcm.com/disclosure.html say a user "shall not reproduce, republish, retransmit, and/or distribute any material contained on this Site" without permission |
| TX manufactured-home tax liens and ownership records, TDHCA (checked 2026-12-23) | mhweb.tdhca.state.tx.us offers free downloads of every county tax lien recorded on a manufactured home, by tax year and county, and of ownership records | blocked | mhweb.tdhca.state.tx.us/robots.txt is `User-agent: *` / `Disallow: /`; nothing else on the host was read. The data would need a public information request, which is the owner's call |
| FL clerk tax deed surplus lists, more counties (checked 2026-12-15, after Pasco) | Osceola (courts.osceolaclerk.com 'Tax Deeds Surplus Funds Available', a daily PDF report, no owner names printed: the parcel is the lead) and Volusia (clerk.org 'TAX DEED SURPLUS' workbook PDF with owner names, no parcel) | built (`fl.osceola.excess_funds`, `fl.volusia.excess_funds`) | Not used, robots.txt names Claude, ClaudeBot or anthropic: Collier (www.collierclerk.com, also a Content-Signal ai-train=no), Hillsborough (www.hillsclerk.com, a ClaudeBot crawl-delay group), Seminole (www.seminoleclerk.org), Pinellas (www.mypinellasclerk.gov), Martin (www.martinclerk.com), Escambia (www.escambiaclerk.com), Citrus (www.citrusclerk.org; the existing `fl.citrus.civil` reads apps.citrusclerk.org) and Polk (www.polkclerkfl.gov). Sarasota and Alachua point to the RealTDM vendor site (not used); Brevard to an online tax deed application. Lee, Palm Beach, Manatee and Flagler answered robots.txt with 403 (no rules); their lists were not surveyed in this pass |
| Marion FL tax deed surplus funds (marioncountyclerk.org, a dated PDF on the Unclaimed Funds page) | Free PDF, robots.txt allows all: sale date, sale number, tax number, parcel, current balance, assessed name | not built (owner decision) | The site's terms of use page claims copyright with a 'retrieval system' clause and a public-domain carve-out: needs the owner's read before use. The names are centred across several lines, so the PDF also needs a block reader |
| SC county tax sale overage lists (checked 2026-12-15) | Calhoun County (calhouncounty.sc.gov; robots allows) posts overage PDFs for the 2021, 2022 and 2023 sales (sale number, taxpayer, map number, overage), each in a different layout | not built | York's overage list (yorkcountysc.gov) answers a Cloudflare 'Attention Required' 403; not used. laurenscounty.us redirects to unrelated sites. Spartanburg and Aiken robots.txt answer Cloudflare blocks; Dorchester 403. Greenville's appsas400/taxsale page is the delinquent sale list (item, map number, name, amount due), not overages. Charleston and Lexington publish sale lists only. Calhoun is a small county with old, per-year layouts: left for a later pass |
| NC county tax foreclosure surplus | None published | not available | Surplus from a tax foreclosure sale is held by the Clerk of Superior Court in the case file (UNC School of Government); no county list was found |
| MI remaining-proceeds (foreclosure surplus) notices | None published as a list | not available | Chippewa posts claim forms only; Saginaw and Bay no list. Wayne (waynecountymi.gov, robots OK) posts 'Properties sold in the 2026 October/September Auction' PDFs (parcel, address, sale amount, bidder name and address): sale results, not remaining proceeds; not built (bidders are private buyers, and the rows would need a sale-result config) |
| CA sheriff property sales, San Bernardino (checked 2026-12-15) | wp.sbcounty.gov/sheriff/property-sales-listings/: WordPress tables of sale date, Sheriff's number, case number, address, APN and notice PDF; robots.txt disallows /wp-admin/ only | built (`ca.san_bernardino.sheriff_sales`) | The notice PDFs are scans with no text layer and are not read; the page names no party or bid |
| AZ Maricopa CivilView sheriff sales (countyId=47) | `az.maricopa.sheriff_sales` already built | built earlier | Still 'No search results found' on 2026-12-15; the fixture stays synthetic |

## Other federal sale notices (checked 2026-11-26)

The Federal Register API was searched for NOTICE documents on loan, note and asset sales and
surplus real property beyond the HUD and BLM queries already loaded
(`us.federalregister.loan_sales`, `us.federalregister.realty_notices`):

| Agency | Result |
|---|---|
| USDA (Rural Development, RBCS) | Two Intermediary Relending Program loan-sale invitations, 1999-2000; none since. Not added. |
| SBA | Business and disaster loan sale notices 2000-2002 only; SBA stopped noticing sales in the Federal Register. Not added. |
| VA | None. |
| GSA | No sale notices: GSA lists surplus real property on realestatesales.gov, whose robots.txt disallows everything. Not added. |
| Treasury, FDIC, others | Only HUD notices match "loan sale" since 2010. |

HUD remains the only federal agency noticing loan sales in the Federal Register.

## Discovery leads reviewed (2026-11-27)

`equity.discovery` returned 90 candidates. 45 are land-bank inventories, Survey123 forms, or
national and foreign layers (land banks are owned by the land bank, so they name no debtor);
19 are the Brooklyn Borough President's 2024 tax-lien maps, one per community district (water
debt by block and lot, no owner); the rest were read field by field:

| Lead | Rows | Result |
|---|---|---|
| Pitt County NC "Delinquent Taxes" (gis.pittcountync.gov) | 8,573 | Not added: a log of payment transactions against bills (TXN_DATE, AMOUNT, BILLALLOCATION), keyed by Pitt's short parcel number, not a list of open balances. Needs a design (net payments per bill) before it can stand for a debt. |
| "DC Tax Liens" (dcgis.org) | 380 | Not added: dcgis.org appears to be Douglas County NE's GIS, not the District's; Douglas County tax liens are already loaded (`ne.douglas.tax_liens`). |
| Muncie IN Fall 2026 tax sale | 630 | Owner name, PIN, minimum bid. Publisher not confirmed (a personal ArcGIS account); held until the county's own list is found. |
| Hammond IN 2027 tax sale | 142 | Deeded owner, mailing address, parcel. Published by a sanitary-district account; held for the same reason. |
| Fulton GA "Tax Deed Activity" (Socrata) | 34,300 | Not a debt list: the assessor's internal deed-processing work queue. |
| Frederick County, McPherson KS, other "tax sale" layers | 2-304 | Too small, no owner field, or a geocoded address list without parcel or owner. |
| Cochise AZ 2026 tax deed layers | — | Already loaded (`az.cochise.tax_deed_auction`). |
| WA candidate surplus funds, Massachusetts settlements | — | Campaign finance and state settlements, not property debts. |

### Wider search, all years (2026-11-27)

ArcGIS Online searched for public layers titled delinquent, tax lien, unpaid tax and tax sale
list, any age, minus configured URLs (235 items). Added: `nc.pitt.delinquent_taxes` (the bill
rows of Pitt's table, owner joined from its parcel table) and `sc.beaufort.delinquent_taxes`
(the Treasurer's interactive tax map). Read and not added:

| Lead | Why not |
|---|---|
| Pittsburgh URA city_tax_delinquent_3yr (12,313) | Same data as `pa.pittsburgh.tax_delinquency` (WPRDC). |
| LA County TTC "Secured Property Taxes Liens" (2.4M) | The current year's direct assessments on every parcel (water, flood control, lighting), not delinquencies. |
| Lake County CO 2021-2025 "Tax Liens" | Prior years' tax lien sales; the current 2026 sale is loaded (`co.lake.tax_lien_sale`); redemption is not shown. |
| Gregg TX delinquent accounts (403), Tyler TX delinquent properties (468) | City copies of county lists (Longview, Tyler), small; Tyler's has no owner. Not in any run's counties. Tyler built 2026-12-23 (`tx.tyler.delinquent_properties`, TX-SMITH run). |
| Harrison MS, Midland, Elgin/Shorb, Tax_Delinquent (MSIDesign, Censeo) and similar | Student, consultant or planning copies; or already loaded (Harrison). |
| Brooklyn 2024 tax lien maps | Borough President's maps of the 2024 NYC lien sale (water debt by block and lot, no owner). |

### Reachable-portal ranked list, status (2026-11-27)

From `research_notes/More free judgment sources/reachable_portals_sweep.md`: #1 NYC DOF Property
Charges Balance is now built (`ny.nyc.dof.past_due_charges`); #2, #5, #9 and #12 were already
loaded. Not added:

| # | Dataset | Why not |
|---|---|---|
| 7 | NYC Law Dept civil litigation `pjgc-h7uv` | Its Tax & Bankruptcy cases are mostly owners' assessment challenges against the City, not debts; 136 City-plaintiff judgments only. |
| 10 | NYC LL159 vacate relocation charges `3bkg-usya` | Unpaid charges are billed through the DOF statement of account, so they are in the DOF past-due charges. |
| 4 | NOLA adjudication fines and fees `f5zm-xkyr` | `la.nola.code_hearing_judgments` already carries each case's unpaid fees. |

### Sweep of the servers we already read (2026-11-27)

Every ArcGIS server and ArcGIS Online org already in config/ was listed for services and
layers named delinquent, tax sale, tax lien, foreclosure, forfeit, redemption, surplus or
excess. Added: `ga.dekalb.delinquent_taxes`, `md.baltimore_city.tax_sale_2026`,
`oh.franklin.delinquent_taxes`, `ga.richmond.delinquent_taxes`; `nc.buncombe.unpaid_bills` now holds back the current roll.

| Lead | Status |
|---|---|
| Mahoning OH county "ALL TAX DELINQUENT PARCELS" (gisapp.mahoningcountyoh.gov, 25,464 parcels with owner, mailing address and a DELINQUENT amount) | **Owner decision:** it overlaps `oh.mahoning.delinquent_taxes` (15,983, a Youngstown/county layer). Loading both would count the same parcels twice; replace one with the other, or keep the current one. |
| Baltimore City 2025 tax sale (15,686, $168.9M) | Held back: no redemption shown, so liens paid since the 2025 sale would count as open. |
| Douglas CO investor- and county-held tax liens (1,395) | Account number only (no parcel id, no owner): cannot be linked yet. |
| Cuyahoga, Dakota MN, St. Mary's MD, Cochise, Kalamazoo, Bluefield layers | Already loaded under other names. |
| Muncie and Hammond IN tax sale lists | Held: Indiana limits commercial use of name and address lists from public agencies (IC 5-14-3-3(f), docs/coverage.md); owner decision. |
| Lexington SC "DelinquentTaxParcels_2023" (1,138) | A 2023 list; not current. |
| Wyandotte KS Tax_Delinquent, Utah County UT May tax sale | The servers answer 403 and 401 (login required). |
| Butler KS 2018 tax sale (7), Evansville IN tax sale layers | Stale or tiny; Indiana layers held for the IC 5-14-3-3(f) decision. |

### Free-data list: big counties (2026-11-27)

Items from the 100-item free-data list, starting with the large counties already in runs.
Liquor licenses and the HUD items are skipped at the owner's request.

| County | Result |
|---|---|
| Dallas TX | **Built:** `tx.dallas.tax_roll_delinquent` (Tax Office TRW file, weekly, free): 24,715 delinquent real property accounts, $240.4M; new TX-DALLAS run, linked by CAD account. |
| Tarrant TX | **Built:** `tx.tarrant.tax_roll_delinquent` (Tax Office roll export, weekly, free; crawl-delay 30 honored): 25,143 accounts, $78.6M base tax, 1,584 with a tax-suit judgment; new TX-TARRANT run, matched by name and address. |
| Summit OH | **Built:** `oh.summit.delinquent_taxes` (Fiscal Office CAMA export SC720_DELQ, weekly, free): 18,185 parcels with an amount, $204.8M; parcel-linked in OH-COUNTIES. |
| Collin TX | **Built:** `tx.collin.tax_roll_delinquent` (Tax Assessor delinquent tax roll zip, free; same collection-system file as Tarrant with Collin's layout): 8,707 delinquent real and commercial accounts, $28.8M base tax due, 152 with a tax-suit judgment; parcel-linked to `tx.statewide.parcels` (CAD id = PROP_ID) in a new TX-COLLIN run. |
| Tulsa County OK Treasurer resale lists (www2.tulsacounty.org; checked 2026-12-23) | **Built 2026-12-23:** `ok.tulsa.excess_proceeds` (146 certificates of the 2026 resale), `ok.tulsa.county_owned` (parcels acquired at the resale). |
| Bell, Brown, Trinity and Calhoun TX appraisal districts that collect the tax (checked 2026-12-23) | **Built 2026-12-23:** `tx.bell.tax_roll_delinquent` (18,285 accounts, $22.6M, data of 2026-12-21; the sheet cuts off years beyond the newest three on 3,140 of them; the complete file is a .rar, not read), `tx.brown.tax_roll_delinquent` (3,933, $2.6M, roll of 2026-12-08), `tx.trinity.tax_roll_delinquent` (6,944 accounts, $9.7M base tax due), `tx.calhoun.tax_roll_delinquent` (2,487, $2.6M), `tx.trinity.trust_property` (285 struck-off properties, linked to parcels). |
| Taylor County TX CAD (taylor-cad.org; checked 2026-12-23) | **Held, owner's decision.** Weekly delinquent roll and adjusted appraisal roll, free, PACS layout. The page's disclaimer: developed "solely for internal use", not for resale. Not built. |
| McCurtain County OK June resale list (mccurtain.okcounties.org; checked 2026-12-23) | Open, not built: a short text PDF for the sale of 2026-06-08, no results printed. |
| Angelina County TX court records (public.angelinacounty.net, Odyssey PublicAccess; checked 2026-12-23) | **Out.** The civil case search form carries an image CAPTCHA. |
| Matagorda TX CAD (matagorda-cad.org; checked 2026-12-23) | Not used. Terms and Conditions bar commercial use and "data scrubbing". No file opened. |
| Smith TX CAD (smithcad.org; checked 2026-12-23) | Not used. robots.txt bars ClaudeBot and anthropic-ai from the whole site. |
| Gonzales County TX resale list (checked 2026-12-23) | **Held.** The site's Disclaimer link serves the home page, so its terms cannot be read. Not opened. |
| Gregg CAD certified data; Orange and Hood CAD transfer histories (checked 2026-12-23) | **Built 2026-12-23:** `tx.gregg.cad_roll`, `tx.gregg.sales` (15,900 transfers since 2016-12-11), `tx.orange.deeds` (37,580), `tx.hood.transfers` (no deed type printed: all OTHER). These hold the full history; each parcel's latest deed also appears in `tx.gregg.parcels`, `tx.orange.parcels` and `tx.hood.parcels` (branch county-parcels-r2): do not count it twice. `tx.gregg.cad_roll` is registered (owner's choice, 2026-12-25) and `tx.gregg.parcels`, the same roll, is not; the match does not read it, and it is not refreshed on a schedule. Gregg prints a rounded price on most transfers (the district's own research): not loaded. |
| More PACS rolls: Bee, Calhoun, Camp, Dimmit, Gillespie, Howard, Kenedy, Kimble, Lavaca, Mason, Newton, Shackelford, Shelby, Titus, Upshur, Yoakum, Trinity, Walker, Wilson TX CAD (checked 2026-12-23) | **Built 2026-12-23:** `tx.<county>.cad_roll`, which add the deed of record to the statewide parcel layer. `tx.wilson.cad_roll` is registered (owner's choice, 2026-12-25) and `tx.wilson.parcels`, the same roll, is not; the match does not read it, and it is not refreshed on a schedule. Liberty not built for the same reason. |
| Orange County TX struck-off property (co.orange.tx.us; checked 2026-12-23) | **Built 2026-12-23:** `tx.orange.trust_property` (19 properties as of 2026-10-07, with tax suit numbers). No terms page on the site. Its tax sales run on sheriffsaleauctions.com: not opened. |
| Angelina County TX delinquent roll (angelinacounty.net tax page; checked 2026-12-23) | **Built 2026-12-23:** `tx.angelina.tax_roll_delinquent` (TRW file run 2025-11-04, the newest posted: 7,309 accounts, $9.2M levy due, 540 with a tax suit; reading equals the file's own report). No terms page on the site; robots.txt allows. |
| Gillespie, Hood, Kendall, Walker TX (appraisal districts that collect the tax and post the delinquent roll; checked 2026-12-23) | **Built:** `tx.gillespie.tax_roll_delinquent` (1,269 accounts, $3.2M base tax due), `tx.hood.tax_roll_delinquent` (5,946, $5.0M, 516 with a tax-suit judgment), `tx.kendall.tax_roll_delinquent` (1,291, $2.1M), `tx.walker.tax_roll_delinquent` (4,464, $7.5M); real property linked to `tx.statewide.parcels`, not in a match run until a real sample tests each reader (monthly rebuild). El Paso's roll is sold ($73.20): not used. |
| Grimes TX delinquent tax rolls (checked 2026-12-23) | **Not used:** the 2008-2025 PDFs sit under `/Portals/`, which grimescad.org's robots.txt disallows. |
| Tax-due search on Pritchard & Abbott appraisal district sites (Clay, Childress, Crane and others TX; checked 2026-12-23) | **Not used:** the terms (/home/privacypolicy, read on claycad.org) offer the service "for interactive use" and "not intended to support electronic transfer of data". |
| Hamilton TN | **Built:** `tn.hamilton.delinquent_taxes` (Trustee delinquent file CTRUDELQ, monthly, free): 11,879 unpaid real property bills on 7,459 parcels, $12.9M owed (2026-11-01 file); each bill names its year's owner; 11,190 linked to `tn.hamilton.parcels` by GISLINK in the TN run. The file's 40,000 business personal property bills (map PER) are not read. |
| Clark NV | **Built:** `nv.clark.delinquent_taxes_fy2026` (Treasurer's annual NRS 361.565 delinquency publication, Excel version): 13,984 parcels delinquent on 2026-05-06, $49.2M with penalties and costs; dated by that as-of date (an annual list: parcels redeemed since stay on it). In NV-COUNTIES, parcel-linked where `nv.clark.parcels` (Las Vegas Valley only) has the APN. |
| Wake NC, Durham NC | Blocked: the file hosts' robots.txt (services.wake.gov, dconc.gov) disallow all crawlers. Wake's daily delinquent file was not downloaded. |
| Pima AZ | The tax roll is sold ($50); the lien sale inventory is on the sale vendor's site. |
| Fulton GA | Sheriff's tax sale list is a scanned PDF (no text layer); no OCR is used. No other free bulk list found. |
| Wayne MI | Only the Treasurer's foreclosed-parcel PDF (parcel numbers, no owners); the auction site is the third-party sale platform. Not loaded. |
| Hennepin MN | No bulk delinquent file; delinquency is shown per parcel in the property search only (no scraping). |
| Palm Beach FL | Tax certificate and tax deed lists are on the vendor auction sites (login), not a county download. |
| El Paso TX | The tax roll file is sold ($73.20); paid sources need owner approval. |
| Bexar TX | No free tax roll export found; per-account search only. |
| Montgomery OH | Search tool only, no export. |

ArcGIS Online search for layers named delinquent, tax sale or tax lien that changed since
2026-06 (2026-11-27): most were already loaded. New ones:

| Layer | Status |
|---|---|
| Albany County NY "AC_DelinquentParcels_11_2026" (RPTSA, 5,174 parcels with owner and SWIS/print key, no amount) | **Owner decision:** the item's license reads "Not an Official Record. Not for use with Collection or Enforcement. Not a Legal Document." Not loaded. |
| Pittsburgh city_tax_delinquent_3yr, DC Tax Liens (380), Harris tax-delinquent parcels | Already covered by `pa.pittsburgh.tax_delinquency`, `dc.otr.delinquent_taxes`, `tx.harris.delinquent_taxes`. |
| Tyler TX Delinquent Properties (468, no owner), Washington Twp delinquencies (340), Dougherty GA 2026 tax sale (139), Shelby AL parcels to be bid (191), Blair PA judicial sale (30) | Small lists; left for a later pass. |
| Nassau County NY weekly unpaid-tax and lien reports (DocumentCenter, 2026-11-20) | Readable: the DQ110 "Delinquent Taxes Unpaid" PDFs (general and school, 441 pages each) parse with the in-house PDF reader into parcel (section/block/lot), owner name, tax year, amount and class; the base-tax CSVs carry no owner. Held for now: no owner address is printed and Nassau is not among the counties in `ny.statewide.parcels` (only unofficial third-party copies of its parcel layer exist), so rows could be matched by name alone. The DQ106 lien summaries list lien numbers and status per parcel without owners. |

### Sheriff and tax sale listings (2026-11-28)

| Source | Result |
|---|---|
| CivilView sheriff and constable sales, 16 more counties | **Built:** Lake IL, Stearns and St. Louis MN, Lorain, Medina and Allen OH, Pottawattamie and Story IA, Shawnee KS, Deschutes and Josephine OR, Snohomish WA, Canyon ID, Guadalupe TX (Constable Pct. 1), Orleans and Ascension Parish LA (with the writ amount). Same page and terms as the NJ and PA configs; wired into their state runs as foreclosure debts and snapshotted daily. |
| CivilView counties with no sales listed today | Palm Beach FL (2 rows, names cut off on the page), Maricopa AZ, Ocean NJ, Kent DE, Dallas County TX constables 1-5, McLennan, Rockwall and Guadalupe TX (other precincts), Champaign IL, Coweta GA, Pulaski AR, Richland OH, Santa Rosa FL, Scott IA: add when the pages carry sales. |
| Colorado public trustee foreclosure lists, commercial use barred (checked 2026-12-24) | **Held for the owner:** Weld (weekly pre-sale lists and notices of election and demand, same reports as Arapahoe) and Montrose (active foreclosures, same report as Clear Creek). Free PDFs, robots.txt allows them, but both sites prohibit using or reusing their information for commercial purposes. The configs are drafted and not committed. Arapahoe, Jefferson and Clear Creek are built on another branch. Nothing was loaded. |
| Colorado public trustee sites that are out (checked 2026-12-24) | robots.txt disallows us: El Paso, Boulder, Summit, Denver, Elbert, Morgan; Larimer answers 403; Eagle puts an image CAPTCHA before each case page; Mesa redirects every page; Delta has an invalid certificate; Prowers and Rio Blanco did not give a robots.txt. Douglas (`apps.douglasco.gov/gts/report?t=1`) is open but shows only the current week, "No Sale" on 2026-12-23: build it when a list is posted. Grand publishes yearly foreclosure books as multi-column tables; its recorder index is already loaded |
| Texas trustee sale lists (checked 2026-12-24) | Potter: monthly text index, already in `tx.potter.recorder_index` as NOTTS. Limestone: surnames only. Hill: one scanned file per notice. Lubbock: robots.txt asks for 300 seconds between requests. No new source. |
| Pennsylvania sheriffs' sale listings on CountySuite Sheriff (Teleosoft, checked 2026-12-24) | **Built** for 7 counties (`api: listing`, `parser: countysuite_sales`): Adams, Bradford, Butler, Greene, Lycoming, Susquehanna (`pa.<county>.sheriff_sales`) and Luzerne (`pa.luzerne.sheriff_sale_listings`). Every sale date from 2016-12-11 on: parties, address, parcel number where printed, judgment amount, postponed or cancelled. Nine more (Centre, Cumberland, Dauphin, Franklin, Lancaster, Lebanon, Monroe, Perry, York) are built by `countysuite_sales.py` on the branch `clear-pa-de-wv-nh`: move these seven to it, or those nine here, when both are merged. **Out:** Beaver and Blair (robots.txt disallows us). `levysales.lyco.org` repeats Lycoming's list |
| Other sheriff's sale pages found on 2026-12-24 | Hancock IN is built on another branch. Fayette PA posts one PDF per sale date with judgment amounts (`fayettecountypa.org/DocumentCenter`): candidate, not built |
| Tarrant County constable monthly tax-sale listings | About 30 accounts per precinct with cause and account numbers only; the accounts and lawsuits are already in `tx.tarrant.tax_roll_delinquent`. |
| Harris County delinquent tax sale listing (hctax.net) | **Built 2026-12-23:** `tx.harris.constable_sales` (131 properties for the 2027-01-05 sale). The earlier note that its accounts are already in `tx.harris.tax_judgments` does not hold: 8 of 131 causes are. |
| Arkansas Commissioner of State Lands auction | Post-auction sales on the vendor's site (registration) and a search tool; no list download. |

### Free-only pass: parcels, state lists, business registries (2026-11-28)

The owner set the rule on 2026-11-28: nothing paid, PACER included (`config/pacer.yaml` keeps
`quarterly_ceiling: null`, which refuses every PACER request).

| Source | Result |
|---|---|
| Kent County MI parcels | The public layer (ParcelsPublicView) has no owner names; the open-data parcel services now answer "Token Required". |
| Will County IL parcels | The service's license bars redistribution or network use without the GIS Department's permission; owner fields not confirmed. Not loaded. |
| Illinois statewide parcels database (ISGS) | Token required. |
| Henrico VA tax parcels | The county's hosted copy is a 735-row 2022 extract. |
| Kentucky and West Virginia SOS bulk business data | Subscription services for prepaid account holders (paid). |
| Ohio SOS business reports (free, monthly) | The site answered with a maintenance page (HTTP 403) on 2026-11-28; retry. |
| South Carolina DOR top delinquent taxpayers | Lists sit in the MyDORWAY web app, behind an F5 bot-defense check and hCaptcha (2026-12-14). Not used. |
| Wyoming DOR excise delinquent taxpayer list | The page answers 404 (moved). |

### Owner decisions of 2026-11-28

The owner approved four held sources (API keys stay on hold):

| Source | Result |
|---|---|
| Albany County NY delinquent parcels | **Built:** `ny.albany.delinquent_parcels`, 5,174 parcels, parcel-linked to `ny.statewide.parcels` (SWIS + SBL) and `ny.local_rolls.parcels` (SWIS + print key) in the NY run. Tagged `not_for_collection_or_enforcement` from the item's license. |
| Indiana tax sale lists | **Built:** `in.hammond.tax_sale_2027` (142 Lake County parcels with owner mailing addresses, parcel-linked to `in.lake.parcels`), tagged `no_commercial_name_address_lists`. The Muncie list is the same sale as `in.delaware.tax_sale`, already loaded. Vanderburgh's 2026 tax sale layer (maps.evansvillegis.com) did not answer from this environment; retry. |
| Nassau County NY delinquent taxes | **Built:** `ny.nassau.delinquent_general_taxes` (6,592 parcels, $24.1M) and `ny.nassau.delinquent_school_taxes` (5,078 parcels, $47.6M) from the weekly DQ110 PDFs, tax year 2026, in the NY run. Nassau's towns are in `ny.local_rolls.parcels`, but the report's section/block/lot did not match the rolls' print keys in a spot check, so rows match by owner name. |
| Florida Sunbiz bulk files | Not built yet. The HTTPS portal (sftp.floridados.gov) has `robots.txt: Disallow: /` for all agents, so it is not used. The state's own instructions invite "a secure FTP client of your choice" with the published Public account, which robots.txt does not govern, but port 22 is closed from this environment: it would run from a GitHub Actions runner and needs an SFTP client library added to `pyproject.toml` (CODEOWNERS). Owner decision 2026-12-14: the shared login counts as phase 2; stay phase 1, not built. |

### No-barrier pass (2026-11-28)

| Source | Result |
|---|---|
| Hamilton TN Trustee delinquent file, business personal property bills | **Built:** `tn.hamilton.personal_property_taxes`, 40,509 bills owed by 14,652 businesses, $12.0M (same free CTRUDELQ file as `tn.hamilton.delinquent_taxes`), in the TN run, matched by name and mailing address. |
| Summit OH Fiscal Office conveyances (SC719_CVPAR) | 624,878 conveyances with grantor, grantee, price, mortgage amount and book/page, but the export stops in 2023 (15,119 that year, none after), so it fails the freshness check. Not loaded. |
| Texas business personal property (Dallas, Tarrant, Collin) | **Built** from the same free roll files as the real property sources: `tx.dallas.personal_property_delinquent` (roll P, 51,791 accounts, $201.4M), `tx.tarrant.personal_property_delinquent` (roll 02, 21,209, $45.1M), `tx.collin.personal_property_delinquent` (roll 002, 11,935, $18.4M); each in its county run, owed by the business, no parcel. `tx.dallas.tax_roll_delinquent` now also reads roll C (commercial real property, per the TRW FAQ's roll codes): 28,421 accounts, $293.1M. |
| Denton TX delinquent tax roll | **Built:** `tx.denton.tax_roll_delinquent` (5,726 real accounts, $20.4M, 279 tax-suit judgments; 4,565 parcel-linked to `tx.statewide.parcels` by the account without its 'DEN' suffix) and `tx.denton.personal_property_delinquent` (roll 002, 7,153 accounts, $11.9M), from the Tax Office's free weekly Tax Code 1.10 files (same attorney-file layout as Collin; the delinquent zip is found by its first member name with a ranged read), in a new TX-DENTON run. |
| Scott County IA tax sale lists | The county site answers with a Cloudflare challenge; not worked around. |
| Nueces TX delinquent file (2026-10-26), Montgomery TX (2024), Williamson TX | Next to check: Nueces has a current delinquent file with an Excel layout; Montgomery's posted roll is from 2024. |
| Tarrant TX mineral interests | **Built:** `tx.tarrant.mineral_interests`, an owner source from the same free weekly roll (roll code 03, mineral): 250,236 producing oil and gas interests owned by 95,578 owners, $1.29B appraised (1,490,305 accounts at $0 not read), each a non-spatial parcel '48439-MIN-<account>' with its lease description, owners and appraised value, in the TX-TARRANT run's owners. |
| Nueces TX delinquent file | The county site answers Akamai "Access Denied" (403) to this client, robots.txt included. |
| Williamson TX tax roll | wilcotx.gov answers with a Cloudflare challenge. |
| Brazoria TX delinquent tax roll | The page found by search now answers 404; no other official link found. |
| Texas delinquent mineral interest taxes | **Built:** `tx.tarrant.mineral_tax_delinquent` (roll 03, 243,044 accounts, $17.3M, 466 tax-suit judgments; linked to the interest's `48439-MIN-` parcel in `tx.tarrant.mineral_interests`), `tx.denton.mineral_tax_delinquent` (roll 003, 23,019, $0.78M), `tx.dallas.mineral_tax_delinquent` (roll N, 1,366, $0.2M), in their county runs. Mobile home rolls are left out on the owner's instruction (2026-11-28). |
| Vanderburgh IN 2026 tax sale | **Built:** `in.vanderburgh.tax_sale_2026`, 513 parcels, $4.58M due before the sale (list as of 2026-08-03), parcel-linked to `in.vanderburgh.parcels`, tagged `no_commercial_name_address_lists`; the server answered on the retry. |
| Kosciusko IN 2026 tax sale | **Built:** `in.kosciusko.tax_sale_2026`, 237 parcels with owner, no amounts (list as last edited 2026-10-12), all on `in.statewide.parcels`, tagged `no_commercial_name_address_lists` |
| Albany County WY 2026 tax sale | **Built:** `wy.albany.tax_sale_2026`, the 139 parcels of the list posted 2026-07-14, $185,495 due, owner and mailing address, all on `wy.statewide.parcels` |
| Kenton County KY 'delinquent_property_tax' layer | Not built: dated 2024-12-18, before those bills were due, and not refreshed since |
| Guilford NC tax lien foreclosures | **Built:** `nc.guilford.tax_foreclosures`, 933 parcels in the county's mortgage-style tax foreclosure (G.S. 105-374) with status and owner, parcel-linked to `nc.statewide.parcels` (PIN + '-000'); new lien option `parcel.suffix`. |
| Harris County delinquent tax sale listing (hctax.net) | **Built 2026-12-23:** `tx.harris.constable_sales` (131 properties for the 2027-01-05 sale). The earlier note that its accounts are already in `tx.harris.tax_judgments` does not hold: 8 of 131 causes are. |
| Nassau NY DQ106 lien summaries | Not loaded: lien number, amounts and status per parcel with no owner, and Nassau parcels link to no owner source, so the liens would attach to nothing. |
| ArcGIS sweep for foreclosure, lien, tax deed and sheriff-sale layers changed since 2026-06 | Besides Guilford: Kodiak Island Borough foreclosures (17, data 2018), Milwaukee 2026 foreclosures (census-tract counts, no parcels), Midland MI and Hopkinsville KY foreclosure layers (empty), Seattle foreclosures by tract: not usable. |
| North Carolina G.S. 105-369 lien advertisements | **Built:** `nc.orange.tax_liens_2025` (Excel, 1,792 parcels, $4.64M), `nc.forsyth.tax_liens_2025` (three PDFs by surname, 7,670 parcels, $9.98M; new lien options: backslash hrefs read as paths, `parcel.rewrite`), `nc.randolph.tax_liens_2025` (13 PDFs, 4,262 parcels, $3.50M); each parcel-linked to `nc.statewide.parcels`, dated January 1 of the tax year, in the NC run. Johnston NC: robots.txt disallows /files/ on both hosts. Davie, McDowell, Lincoln: 2024 lists. |
| Missouri DOR child support lien list (data.mo.gov 7t5a-79ri) | 183 vehicle liens, VIN only, no names. Not usable. |
| Fulton GA "Tax Deed Activity" (sharefulton 7dey-txkb) | The Assessor's deed-processing workflow log, not tax-deed sales. Not usable. |
| NYC DOF Scofftow cases (qmh3-uvgq) | Booted/towed vehicles for parking judgments: plate only, no names. Not usable. |
| New Orleans adjudication hearings, all departments (uzyk-jrck) | Address and fees, no parcel id or owner; code cases already in `la.nola.code_hearing_judgments`. |
| SEC litigation releases, CFPB and FTC enforcement orders | Free-text announcements: defendants and amounts would have to be read out of prose. Not loaded. |
| Cobb County GA Tax Commissioner delinquent tax list | **Built:** `ga.cobb.delinquent_taxes` (monthly PDF, 2026-11-09 list: 16,575 unpaid bills, $58.6M, tax years 2021-2026), parcel-linked to `ga.cobb.parcels`, in the GA run; the link finder now honors a page's `<base href>`. |
| Greene County MO 2026 tax sale list (Collector, 8/21/2026) | **Owner decision:** the PDF says it "is provided for research purposes only" and use "for any purpose not explicitly authorized by the Greene County Collector is prohibited". About 100 parcels. Not loaded. |
| Jefferson County CO lien-sale advertisement, Columbus GA tax sale list, Chatham NC delinquent lists, Saluda/Richland SC | Jefferson's notice answers 404; Columbus's list page is empty (no sale posted); Chatham answers 403; Richland SC links no list, Saluda is small. |
| Faulkner County AR "26augdre.pdf" (Collector uploads) | A monthly "Collection Distribution" report (July 2026 receipts by district), not a delinquent list. Not usable. |
| Johnson County IA 2026 delinquent tax list (Treasurer, Gazette proof) | Newspaper proof for the June 15, 2026 sale, already held: three flowing columns with owner, parcel, item and dotted-leader amount, so rows cannot be cut reliably. Revisit if the Treasurer posts a table. |
| Arkansas Commissioner of State Lands unsold tax-delinquent parcels (auction.cosl.org) | **Built:** `ar.cosl.unsold_tax_parcels`: every parcel certified to the State and left unsold at auction, still redeemable by the owner (2026-11-28: 2,604 parcels in 48 counties, $3.02M in minimum bids = taxes, interest, penalty and costs), parcel-linked to `ar.statewide.parcels`, in the AR run, snapshotted daily. The County Reports "Tax Turnback" files are money returned to counties (and .xls only), not used. |
| Alabama Department of Revenue transcripts of tax-delinquent land held by the State | **Built:** `al.dor.state_held_tax_land`: one weekly PDF per DOR county code (68), 15,992 State-held certificates of sale in 40 counties, $7.84M bid at tax sale, sold to the State 1983-2026; parcel-linked to the 16 county layers (exact ids checked live: 12/12 in most counties, 8/12 Mobile), in the AL run. The in-house PDF reader now decodes ASCII85 streams (Oracle Reports). |
| Jefferson County KY (Louisville) Clerk delinquent property listing | **Built:** `ky.jefferson.delinquent_tax_bills`: the real estate bills eligible for the July 2026 certificate-of-delinquency sale (3,568 bills, tax year 2025, $9.64M), in the KY run. No Jefferson County owner layer is loaded (LOJIC's services answered "maintenance" on 2026-11-28; the PVA's owner data is not offered free), so they meet owners in the Northern Kentucky layers only. The tangible-property .xlsx (367 business accounts, bill number and name in one cell) is not read. |
| Oklahoma County OK personal property tax notice (oklahomacounty.org; checked 2026-12-23) | **Built 2026-12-23:** `ok.oklahoma.personal_tax` (May notice, 6,570 entries, $11.1 million, equal to its own count and total). The Sheriff's foreclosure sale list is sold for $4 or posted on Bid4Assets: not used. |
| Jefferson County TX delinquent tax sale (jeffcotax.com; checked 2026-12-23) | **Built 2026-12-23:** `tx.jefferson.sheriff_sales` (132 properties for the 2026-12-01 sale, 31 pulled). No terms page on the tax office site; the county's main site has an accuracy disclaimer only; robots.txt allows. The separate resale lists of struck-off property (a March and a June 2026 file on jeffersoncountytx.gov) were not opened. |
| Foreclosure (trustee's sale) notices on 70 Texas county websites (checked 2026-12-23) | **Built 2026-12-23:** `tx.county_sites.sale_notices` (473 notices, 34 of them owners' association lien sales; 287 name a debtor; 20 counties: Archer, Armstrong, Brown, Cooke, Crane, DeWitt, Franklin, Frio, Gaines, Hansford, Hill, Jones, Kimble, Kinney, Lamb, Oldham, San Patricio, Sutton, Swisher, Yoakum). It holds only the notices whose PDF carries text, not every notice posted. Held for the owner, whose disclaimer link does not open: Coleman, Hardin, Cottle, Sherman, Sterling, Wheeler. Out: Reagan (reCAPTCHA on the page). No readable notices when checked (mostly scans): Angelina, Brooks, Castro, Cochran, Concho, Crockett, Crosby, Duval, Edwards, Floyd, Freestone, Garza, Glasscock, Goliad, Harrison, Jasper, Karnes, Kendall, Kleberg, Lee, Lynn, Marion, Matagorda, McCulloch, Menard, Montague, Morris, Ochiltree, Rains, Roberts, Robertson, Rusk, Shelby, Stephens, Terrell, Terry, Titus, Tyler, Waller, Wilbarger, Young, Zapata, Zavala. |
| Oklahoma County OK Treasurer lists (oklahomacounty.org, docs.oklahomacounty.org; checked 2026-12-23) | **Built 2026-12-23:** `ok.oklahoma.tax_delinquent` (September notice, 19,079 accounts), `ok.oklahoma.excess_proceeds` (129) and `ok.oklahoma.county_owned` (193). The terms page sets no use limit; robots.txt allows. Not opened: the Treasurer's personal property notice and the 2026 resale publication (the resale is over). The lien docket links go to a host whose robots.txt cannot be read (iisprod2019) or to SharePoint. |
| Oklahoma County Treasurer active resale list | The 2026 resale is complete ("See You Next Year"); the list is empty until the next resale. Revisit in May. |
| Knox County TN Trustee Tax Sale 25 results (trustee.knoxcounty.org) | 4-page PDF of the June 2026 sale: defendants, minimum bid and excess proceeds (about 100 parcels). Knox is outside the TN Comptroller's statewide parcel system and no Knox owner layer is loaded, so it would match no parcel; small. Not loaded for now (excess proceeds are a possible lead type later). |
| Nashville (Davidson) Clerk and Master delinquent tax sales | The sale lists are published only in the Nashville Ledger; the page gives dates, no list. |
| Shelby County TN delinquent tax sale list | **Built 2026-12-23:** the Trustee's site now links two files: `tn.shelby.delinquent_taxes` (the lawsuit list: owner, mailing address, unpaid tax) and `tn.shelby.tax_sale_parcels` (parcels set for the next sale). |
| Greenville County SC Forfeited Land Commission list, Oconee SC sale list | Greenville's FLC list online is from 2020 (stale); Oconee's sale-list page links no file. |
| Yellowstone County MT delinquent parcel list (Treasurer, Tax Sales) | The page says the list is posted "at the bottom of this web page" in the assignment season; not posted on 2026-12-02. Revisit in July. |
| Larimer County CO tax lien sale list | larimer.gov answers a Cloudflare challenge (403): not fetched. |
| Mississippi Secretary of State tax-forfeited inventory | Search needs an account, and sos.ms.gov answers a bot challenge (403): not usable. |
| Seminole County FL delinquent real estate tax list | Published only as newspaper notices on a third-party notice site (seminolecountyfl.column.us, a JavaScript app); no file. |
| Escambia County FL tax certificate sale list | Only the 2023 sale PDF is posted (stale). |
| Miami-Dade Tax Collector delinquent tangible personal property notice | mdctaxcollector.gov answers a Cloudflare challenge (403): not fetched. |
| Leon County FL Tax Collector certificate lists (open, county-held, redeemed) | **Robots:** the zipped spreadsheets (4,821 open certificates with owner, holder and face amount on 2026-11-02) are served under /Portals/, which leontaxcollector.net/robots.txt disallows. Not fetched. |
| LienHub county-held certificate lists (Charlotte, Hillsborough and other FL counties) | lienhub.com answers a Cloudflare challenge (403), robots.txt included: not fetched. |
| Sarasota County FL county-held tax certificates | **Built:** `fl.sarasota.county_held_certificates` (PDF, 232 certificates 2020-2026, $96.6K face), parcel-linked to `fl.statewide.parcels`, in the FL run. |
| Palm Beach County FL county-held tax certificates | **Built:** `fl.palm_beach.county_held_certificates` (spreadsheet replaced with each update; 831 certificates on 2026-12-02), parcel-linked to `fl.statewide.parcels` (PIN without dashes), in the FL run. |
| Geauga County OH delinquent land list (Auditor real estate site, CSV export) | **Built:** `oh.geauga.delinquent_taxes` (868 parcels, tax year 2025, $17.67M), in the OH-COUNTIES run, matched by owner name (no Geauga owner layer loaded). The same vendor site serves Logan (export empty on 2026-12-02) and Guernsey (county-wide export empty, but each township list exports: **built** 2026-12-23, `oh.guernsey.delinquent_taxes`, 1,080 rows; its tax sale PDF sits under the `/Media` path robots.txt bars) and Lorain (already loaded from its GIS layer). Geauga also publishes a daily full-county extract (PublicRecordsExtract.zip, 366 MB of XML: owners, appraisal, transfers, payments); a reader for it would add Geauga owners and values. Logan, Guernsey and Lorain answer 404 for that extract. |
| Lee, Pinellas, St. Lucie FL county-held certificate lists | Lee's list is on LienHub (Cloudflare); Pinellas's tax portal (pinellas.floridatax.us) is a per-account search with no list; St. Lucie's site links no certificate list. |
| NYS DTF Top 100 delinquent taxpayers (individuals, businesses) | **Built:** `ny.dtf.top100_individuals` and `ny.dtf.top100_businesses` (the same pages, updated July 1, 2026; warrants filed from 2025-07-01 are skipped because `ny.dtf.tax_warrants` already holds them), in the NY run. The HTML reader repeats rowspan cells down and file sources read 'Sep 30, 2021' dates (`text_dates`). |
| Pike County PA 2026 judicial sale | **Built:** `pa.pike.judicial_sale` (7 parcels; the owner as listed for the sale, with the roll's mailing address on unsold repository parcels), in the PA run. |
| Allegheny County PA conservatorship filings (WPRDC) | **Built:** `pa.allegheny.conservatorship_filings` (582 Act 135 petitions; only petitioners are named, the owner comes from the parcel), in the PA-ALLEGHENY run. |
| King County WA Real Property Tax Receivables (dkna-i698) | **Built:** `wa.king.rp_tax_receivables` (receivables still owed, per tax account; see its config for how the account is tied to a parcel and owner). |
| Carbon County PA judicial sale layer | **Built:** `pa.carbon.judicial_sale` (the county's 'Judicial_Sale_Parcels' layer; its service description says 2019, see the config). |
| Cincinnati Vacant & Foreclosed Property Registration (w3jp-dfxy) | Address and case status only: no owner name and no parcel id. **Built 2026-12-11** as `oh.cincinnati.vacant_foreclosed_registrations` (OTHER instruments by address, like `oh.cincinnati.code_enforcement`; see "Code violations, vacancy and demolition orders" below). |
| Pierce County WA Tax Parcels (PCWA_OpenData) | **Built:** `wa.pierce.parcels` (340,482 parcels: values, site and mailing address, senior / disability exemption; no owner or taxpayer names, as Business_Name is the business on site, not the owner), in the WA run. |
| Arkansas COSL post-sale results (cosl.org/Home/PostSaleResult) | Sold parcels with sale number, date, parcel and bidder, rendered without an HTML table, and no former owner: adds little to `ar.cosl.unsold_tax_parcels`. Not loaded. |
| Bexar County TX Clerk foreclosure notices (ForeclosuresProd MapServer) | **Built:** `tx.bexar.mortgage_foreclosures` and `tx.bexar.tax_foreclosures` (notices of foreclosure sale by document number and address). |
| Florida DOR NAL/SDF/NAP tax-roll files (floridarevenue.com PTO Data Portal) | **Built:** `fl.dor.nal`, `fl.dor.sdf` and `fl.dor.nap`, in the FL run. |
| Hamilton County TN Assessor export (AssessorExportCSV.zip) | Redundant: `tn.hamilton.parcels` already loads owners and mailing addresses from the county GIS. |
| Alameda County CA Parcels, Clark County WA Taxlots for Public Use | **Built:** `ca.alameda.parcels` and `wa.clark.taxlot_sales` (no owner names in either layer; values, mailing addresses, exemptions and sales). |
| Cook County Assessor tax-exempt parcels (vgzx-68gb), commercial valuation (csik-bsws) | **Built:** `il.cook.tax_exempt_parcels`. The commercial valuation table has no owner names: not loaded. |
| Buffalo NY 2026 Final Assessment Roll (data.buffalony.gov 4t8s-9yih) | Redundant: `ny.local_rolls.parcels` already carries every Erie County city and town roll, Buffalo included. |
| NJ Treasury SR-1A sales files | Grantee names blank (Daniel's Law), as recorded in docs/sources/recorder-sources.md: cannot show a debtor's transfers. Not loaded. |
| Dallas, Travis, Harris CAD bulk exports (dallascad.org DataProducts, traviscad.org largefiles, hcad.org pdata) | **Built:** `tx.dallas.cad_roll`, `tx.travis.cad_roll` and `tx.harris.cad_roll` (monthly rebuild). |
| San Patricio County TX tax roll file (sanpatriciocountytx.gov tax office page; checked 2026-12-23) | **Built 2026-12-23:** `tx.san_patricio.tax_roll_delinquent` (TRW file run 2026-12-07: 7,854 accounts, $19.9M levy due, 1,166 with a tax suit; reading equals the file's own report). Disclaimer is about accuracy and liability; no robots.txt (404); no CAPTCHA. |
| Montague County TX excess proceeds (co.montague.tx.us District Clerk page; checked 2026-12-23) | **Built 2026-12-23:** `tx.montague.excess_proceeds` (one-page PDF dated 2026-11-04: 23 rows, style, cause number, amount held). No terms or disclaimer linked from the page; no robots.txt (404); no CAPTCHA. |
| Kerr County TX delinquent tax roll (kerrcountytx.gov tax office page, csv on legacy.co.kerr.tx.us; checked 2026-12-23) | **Built 2026-12-23:** `tx.kerr.tax_roll_delinquent` (file of 2026-12-03: 1,995 accounts with past-due base tax, $1,710,196.08; taxes on 2023-2025 bills that turn delinquent after the read day, $81,774, are left out). The csv is a PACS collection export cut into pieces; the owner's name can lack a space where it was cut. 842 accounts linked to a parcel through the state's StratMap file. No terms linked; robots.txt of the file server bars pdf and image files, not the csv (so the county's foreclosure notice PDFs there are not read); no CAPTCHA. |
| Red River County TX tax roll file (co.red-river.tx.us tax office page; checked 2026-12-23) | **Built 2026-12-23:** `tx.red_river.tax_roll_delinquent` (export of 2026-12-19: 2,420 accounts past due, $1,838,042.96; the reading equals the file's own count and amount for every year; 46 accounts with an unknown owner, $73,630.64, and the 2026 bills, due by January 31, 2027, are left out). 1,307 accounts linked to a parcel through StratMap. No terms linked from the page; no CAPTCHA. |
| Hopkins County TX excess proceeds (hopkinscountytx.org District Clerk page; checked 2026-12-23) | **Built 2026-12-23:** `tx.hopkins.excess_proceeds` (PDF through 2026-11-30: 12 balances, $323,895.93, equal to the printed total). No terms linked from the page; no CAPTCHA. |
| Palo Pinto TX excess proceeds, Randall TX struck-off property, McMullen and La Salle TX tax sale notices (county sites; checked 2026-12-23) | Not built: Palo Pinto prints cause numbers, dates and amounts with no name or property; Randall's lists name no former owner; McMullen's notices are scans; La Salle's linked files answer 404. |
| Real County TX delinquent roll (co.real.tx.us tax office page; checked 2026-12-23) | **Built 2026-12-23:** `tx.real.tax_roll_delinquent` (PDF with text run 2026-12-15: 448 accounts, $526,460.11, tax years 1999 to 2025; reading equals the printed total and count). The disclaimer states no limit on use; robots.txt allows; no CAPTCHA. |
| Angelina, Aransas, Hardin, Hill, Medina, San Patricio, Waller, Washington TX CAD roll exports (checked 2026-12-23) | **Built 2026-12-23:** `tx.angelina.cad_roll`, `tx.aransas.cad_roll`, `tx.hardin.cad_roll`, `tx.hill.cad_roll`, `tx.medina.cad_roll`, `tx.waller.cad_roll`, `tx.san_patricio.cad_roll`, `tx.washington.cad_roll`: the deed of record (date, number or volume and page) the statewide parcel layer does not carry. Angelina withholds every owner name. |
| Bell, Brazos, Kaufman CAD roll exports; Bell, Brazoria, Fort Bend CAD transfer files (checked 2026-12-23) | **Built:** `tx.bell.cad_roll`, `tx.brazos.cad_roll`, `tx.kaufman.cad_roll`, `tx.bell.sales`, `tx.brazoria.sales`, `tx.fort_bend.deeds` (monthly rebuild). |
| Tarrant, El Paso, Hays, Lubbock CAD exports (tad.org, epcad.org, hayscad.com, lubbockcad.org; checked 2026-12-23) | **Not used:** each robots.txt is Cloudflare's managed file, which disallows ClaudeBot on every path. El Paso's Acceptable Use Policy also bars automated tools, though its section 2.2 points bulk users to the Open Government export files. |
| Grayson, Parker, Taylor CAD sites (graysonappraisal.org, parkercad.org, taylorcad.org; checked 2026-12-23) | **Blocked:** Grayson and Parker answer HTTP 403; Taylor's robots.txt could not be read as allowed. Not retried. |
| Denton CAD data downloads (dentoncad.com) | The site serves a "Public Portal" shell to plain HTTP (even /robots.txt), so terms and robots cannot be read. Owners already come from `tx.statewide.parcels`. Not loaded. |
| Missouri DNR asbestos abatement project notifications (data.mo.gov 6kbj-tfd9) | Project notices naming the building owner and contractor; not a debt, licence or ownership record. Not loaded. |
| Oregon SOS campaign finance penalty notices (data.oregon.gov fku5-vh2b) | Penalties owed by political committees, not people or property owners. Not loaded. |
| Virginia DPOR regulant lists (dpor.virginia.gov/RegulantLists) | **Built:** `va.dpor.contractors`, `va.dpor.real_estate` and `va.dpor.common_interest` (26 files), and `va.dpor.regulants` (the other 144 current and active board files: appraisers, architects and engineers, cosmetology and more), refreshed every 5 business days. Inactive files left out (no status column). |
| California DRE licensee list (secure.dre.ca.gov/datafile/CurrList.zip) | **Built:** `ca.dre.licensees` (salespersons, brokers, corporations and officers, updated daily); the licence CSV reader reads a zip member in byte windows of the uncompressed file. |
| Missouri county clerk liquor licences (data.mo.gov hbmv-rqk9) | **Built:** `mo.atc.county_clerk_licenses`. |
| Cincinnati business licences (data.cincinnati-oh.gov 7dk3-gngs) | `business_name` is empty on all 35,383 rows: names no licensee. Not loaded. |
| Code enforcement: Chicago 22u3-xenr, NYC HPD wvxf-dwi5, KCMO vq3e-m9ge/ax3m-jhxx, Cincinnati cncm-znd6, Cambridge f8su-kv88, Montgomery MD k9nj-z35d/qdey-wt67 | **Built:** `il.chicago.building_violations`, `ny.nyc.hpd_violations`, `mo.kansas_city.npd_violations` and `mo.kansas_city.dangerous_buildings`, `oh.cincinnati.code_enforcement`. Cambridge and Montgomery MD: no owner names and no amounts owed; not loaded. 2026-12-11: Montgomery MD k9nj-z35d **built** as `md.montgomery.housing_code_violations` (address-only OTHER instruments, as Chicago and Cincinnati are); Cambridge and Montgomery MD qdey-wt67 still not loaded. |

### Sales under writs of execution (2026-12-01)

| Source | Result |
|---|---|
| Jacksonville Sheriff (Duval FL) public auction notices | **Built:** `fl.duval.sheriff_writ_sales`. Only open notices are linked (1 on 2026-12-01); taken-down notice pages answer 404 (search-engine URLs from 2023-2025 all gone), so history accrues from the daily snapshot only. |
| PBSO (Palm Beach FL) sheriff's sale list and notice PDFs | **Built:** `fl.palm_beach.sheriff_writ_sales`: 33 notices (26 cases, about 18 months) from Word PDFs with a text layer, read by the in-house PDF reader (`flow_text`). PBSO terms allow viewing and copying for informational use; reproduction or distribution needs permission, so read internally only (owner approved internal use, 2026-12-01). |
| Tarrant County Constable Pct. 3 monthly listings, "Writs of Execution" | **Built:** `tx.tarrant.constable3_writ_sales`: 25 writs over 5 monthly pages (Sep 2026 to Jan 2027), cause, plaintiff vs. defendant, property address. Crawl-delay 30 honored; the directory URL answers 403, the `.html` page serves. No judgment or writ date printed. Other precincts not checked. |
| Fort Bend County Constables Pcts. 1 and 3 property-sale notices | **Built:** `tx.fort_bend.constable_sales`: 9 of 15 linked notices have a text layer (judgment date, amount, rate); the other 6 are scans and are skipped. |
| Fort Bend County Constable Pct. 2 property-sale PDFs | Not read: scanned images with no text layer (no OCR). |

### Sheriff and commissioner sale pages naming the parties (2026-12-01)

Added: `ok.okcounties.sheriff_sales` (26 OKCounties.org county sites, current and archived
pages), `ok.bryan.sheriff_sales`, `ky.jefferson.commissioner_sales` and
`ky.jefferson.commissioner_sale_results`, `ia.county_sites.sheriff_sales` (Boone, Cedar,
Chickasaw, Des Moines, Iowa, Jones, Keokuk, Poweshiek, Woodbury) and `ia.johnson.sheriff_sales`.

| Lead | Status |
|---|---|
| Muskogee OK sheriff sales | Its OKCounties.org pages list none (the archive's pager counts 0 events) and no other sheriff list was found; kept in the OKCounties config so a posting is read. |
| Bryan OK on OKCounties.org | Empty there too; the sheriff posts the list on bryancountyso.com (now `ok.bryan.sheriff_sales`). |
| 14 other OKCounties.org counties (Coal, Grant, Greer, Jefferson, Johnston, Kingfisher, Latimer, McCurtain, Osage, Sequoyah, Texas, Tillman, Woodward; Marshall has one 2018 sale) | No sales posted on 2026-12-01; kept in the config. |
| Humboldt IA | humboldtcounty.iowa.gov has no sheriff-sales page (the module path answers "not found"). |
| Jefferson KY commissioner results 2011-2015, and the newest sale dates | 2011-2015 workbooks name no parties (2011-2013 are .xls); the latest sale dates are posted as RTF until merged into a quarterly workbook. Neither is read. |
| Iowa County IA and Chickasaw IA | Iowa County's notice files are numbered only and its page has no caption; Chickasaw shows no case or parties: their sales load with no parties (property address only). |

### Judgment amounts and recorder indexes (2026-12-05)

- **Harris County District Clerk civil judgments** (`tx.harris.district.civil_judgments`,
  25,647 judgments): no free file has an amount. The monthly extracts and the field-code list
  carry case, parties, judgment date and disposition only. Amounts are in the judgment
  documents, which need a registered District Clerk account (a login): owner decision.
- **Citrus County civil** (`fl.citrus.civil`, 25,549 judgments): the bulk export's docket
  text states an amount on very few cases. `judgment.principal` is now filled only where a
  docket line says "JUDGMENT AMOUNT $..." and there is exactly one such amount (19 judgments
  in the current export). The judgments themselves are recorded in Official Records, whose
  terms forbid automated access; route: a Chapter 119 records request.
- **Recorder indexes**: Harris County Clerk built (`tx.harris.clerk.rp`); Wayne MI and
  Miami-Dade are behind Cloudflare challenges and Citrus OR terms forbid automation. Details,
  phase-2 and paid options: `recorder-sources.md`, "Mortgage and release coverage, priority
  counties".

### Environmental sites and designations (2026-12-11)

- **EPA hosts closed to scripts by robots.txt:** `semspub.epa.gov` (Superfund site documents)
  and `enviro.epa.gov` (Envirofacts pages) `Disallow: /`; `geopub.epa.gov` disallows
  `/arcgis/`. Used instead: EPA's layers on ArcGIS Online (`services.arcgis.com`, no
  robots restriction) and the ECHO Exporter (`echo.epa.gov/files/echodownloads/`, allowed,
  Crawl-delay 10). Built: `us.epa.npl_sites`, `us.epa.npl_boundaries`,
  `us.epa.cimc_brownfields`, `us.epa.echo.facilities`.
- **ACRES cleanup dates:** not in any current bulk file. The CIMC Sites layer gives only
  indicators; EPA's `ACRES_cleanups_10_19_21` layer has completion dates but is a 2021
  snapshot; Envirofacts (`data.epa.gov/efservice`) has no ACRES table. Not loaded.
- **`tigerweb.geo.census.gov`:** robots.txt answers with a "Request Rejected" page; not used
  (TIGER/Line files on `www2.census.gov` instead).
- **NWI state shapefiles:** the shapefile download names return 403 (not published); the
  state geopackages exist (Albers, 45 MB to 3.3 GB) but need a reprojection step. Built
  instead: `us.fws.nwi` from the FWS Wetlands MapServer, per county box. Details:
  `environment-designations.md`.

### Code violations, vacancy and demolition orders (2026-12-11)

City and county open data searched through the Socrata discovery API, ArcGIS Online search and
CKAN package search, then each candidate read live (row count, date range, fields, robots.txt,
license). All built sources are generic lien-adapter configs (`config/liens/`, and
`config/deeds/ny.nyc.dob_violations.yaml` for its YYYYMMDD text dates), each with a pseudonymized
fixture; none is in a match run except as noted. Inspector names and phones, e-mail
addresses and free-text notes are left out with `select`.

| source_id | Publisher | Rows on 2026-12-11 |
|---|---|---|
| `nc.charlotte.code_enforcement_cases` | Charlotte HNS (ArcGIS) | 427,279 cases 2019-2026, Mecklenburg parcel |
| `nc.charlotte.demolition_orders` | Charlotte HNS orders to demolish (ArcGIS, append) | 13 |
| `nc.greensboro.code_compliance_cases` | Greensboro (ArcGIS table) | 98,696 cases 2011 to 2024-06 (no newer rows), owner and mailing address |
| `nc.durham.code_violations` | Durham NIS open cases (ArcGIS Online, append, listed_on) | 997 |
| `nc.fayetteville.code_enforcement` | Fayetteville (ArcGIS, rolling 12 months, append) | 14,907 |
| `az.scottsdale.code_violations` | Scottsdale (ArcGIS) | 18,912 since 2021-09, Maricopa APN |
| `az.maricopa.code_violations` | Maricopa County unincorporated (ArcGIS Online) | 2,742 (2008 to 2024-11), APN |
| `ga.dekalb.code_enforcement` | DeKalb County (ArcGIS, Hansen) | 34,677 (2011-2026) |
| `tn.nashville.property_standards_violations` | Metro Nashville Codes (ArcGIS Online) | 43,101 since 2023-12, owner and parcel |
| `mi.detroit.completed_demolitions` | Detroit (ArcGIS Online) | 31,959 (2014-2026), parcel |
| `mi.detroit.demolition_pipeline` | Detroit (ArcGIS Online, append, listed_on) | 30 |
| `md.baltimore_county.vacant_properties` | Baltimore County PAI vacant registry (ArcGIS) | 631, owner and tax account |
| `tx.plano.property_standards_violations` | Plano (ArcGIS) | 238,399 since 2000 |
| `tx.plano.substandard_structure_violations` | Plano (ArcGIS) | 30,273 since 2010 |
| `al.montgomery.code_violations` | City of Montgomery (ArcGIS) | 95,215 since 2021; 8,612 'Lien Filed' and 4,143 'Lien Released' read as STATUTORY_LIEN (debt kind `code_enforcement_lien`) |
| `co.el_paso.code_violations` | El Paso County CO (ArcGIS Online; year only) | 6,625 |
| `ky.louisville.property_maintenance_violations` | Louisville Metro Codes (ArcGIS Online, rolling 30 days, append) | 14,500 violations with citation amounts (debt kind `code_enforcement_charge`) |
| `tx.fort_worth.code_violations` | Fort Worth (ArcGIS; the Socrata copy spnu-bq4u is gone) | 89,923 since 2014 |
| `oh.youngstown.code_violations` | Youngstown (ArcGIS Online, append) | 1,760 open, 519 dated, Mahoning parcel |
| `wi.milwaukee.vacant_buildings` | Milwaukee DNS (CKAN CSV download; CC-BY) | 1,795, tax key |
| `ny.nyc.hpd_vacate_orders` | NYC HPD (Socrata tb8q-a3ar) | 9,073, BBL |
| `ny.nyc.hpd_relocation_charges` | NYC HPD Local Law 159 (Socrata 3bkg-usya) | 8,972 building-months with relocation cost (debt kind `code_enforcement_charge`) |
| `ny.nyc.fdny_vacate_list` | FDNY (Socrata n5xc-7jfa) | 357, BBL |
| `ny.nyc.hpd_aep_buildings` | NYC HPD AEP (Socrata hcir-3275) | 4,387, BBL |
| `ny.nyc.dob_violations` | NYC DOB BIS violations (Socrata 3h2n-5cm9) | count timed out; BBL |
| `la.baton_rouge.condemnations` | Baton Rouge (Socrata uu23-j77y; Public Domain) | 1,168 |
| `la.nola.code_abatements` | New Orleans (Socrata xv8z-gn8b) | 7,240 |
| `la.nola.lot_abatement_cases` | New Orleans chapter 66 (Socrata xhih-vxs6) | 23,535 |
| `tx.austin.code_cases` | Austin (Socrata 6wtj-zbtb; Public Domain) | 82,538 |
| `tx.austin.repeat_offender_violations` | Austin (Socrata cdze-ufp8) | 3,153 |
| `md.montgomery.housing_code_violations` | Montgomery County MD DHCA (Socrata k9nj-z35d; Public Domain) | 973,724 items ('No Violations Observed' items skipped) |
| `mo.kansas_city.demolished_dangerous_buildings` | Kansas City MO (Socrata u8q5-qug6; ODbL) | 1,912 |
| `oh.cincinnati.vacant_foreclosed_registrations` | Cincinnati (Socrata w3jp-dfxy; Public Domain) | 7,200 |

Not built:

| Candidate | Reason |
|---|---|
| Boston ISD Building and Property Violations (data.boston.gov 800a2663...) | The dataset page now answers a Cloudflare Turnstile challenge (403, 'Turnstile verification required'): not fetched. The portal's robots.txt also disallows /api/ and /datastore/. |
| Reading PA Code Violations (readingpa.data.socrata.com b2kb-9vvv) | robots.txt on the host is `Disallow: /` (all paths, /resource/ included). |
| Milwaukee vacant buildings on milwaukeemaps.milwaukee.gov (ArcGIS) | robots.txt `Disallow: /`; the same registry is read from the CKAN CSV download instead. |
| Dallas code violations (Socrata) | Stale: 2018-2019 only. |
| Fort Worth Code Violations (data.fortworthtexas.gov spnu-bq4u) | Stale or 404; the city's ArcGIS copy is built. |
| Houston DON code enforcement (CKAN XLSX) | Last updated 2023. |
| Prince George's County MD code violations (9hyf-46qb) | Stale: last rows 2021. |
| Gainesville FL code violations (vu9p-a5f7) | Stale: last rows 2023. |
| Pierce County WA code enforcement (9wmg-abtz), San Mateo County housing violations (g2nt-tbkx) | Quarterly or yearly counts only, no cases. San Mateo's robots.txt is also `Disallow: /`. |
| Marin County code enforcement (ti2m-gwng) | 520 rows, no dates. |
| Cambridge MA housing code violations (f8su-kv88) | Kept as decided: small, no owner, amount or parcel. |
| Fresno, Topeka, Huntington WV code layers | Only enforcement-area polygons, no cases. |
| Augusta GA demolition list | An address list with no dates. |
| South Bend demolition orders | Labelled "Historic / Non-Authoritative", 80 rows, last 2025-04. |
| Wake County "codecases_90days_test" | A test layer. |
| NYC DOB Safety Violations (855j-jady) | Elevator and device violations, not building condition. |
| Phoenix, San Antonio, Jacksonville, Atlanta, Denver, Memphis | No open code-case dataset found. |

### Re-checked outside the cloud proxy (2026-12-14)

A probe from a non-cloud connection (GET only, robots.txt first, an honest user agent, no
logins, forms or retries past a challenge) of the hosts this environment's proxy refuses. The
lake bundles were read the same day. "Proxy-blocked here" in this file means only this
environment: the GitHub Actions lake job is not behind it, and every reachable source below was
already built there.

| Host | Probe result | In the lake |
|---|---|---|
| data.pa.gov `xvd7-5r2c` | reachable; about 4.22M rows, one per business and officer; Public Domain | **built** `pa.dos.business`: 2,386,129 businesses, 2,806,945 roles |
| idh-be.iowa.gov dataset 554 | reachable; one zipped CSV with registered agent name and address (byte ranges ignored) | **built** `ia.sos.business`: 351,617 entities, 350,993 agents |
| jpwebsite.harriscountytx.gov PublicExtracts | reachable; civil extracts as CSV, TSV or XML by date range (Civil Cases Filed under maintenance) | **built** `tx.harris.jp.judgments` (858,649 instruments), `tx.harris.jp.civil_judgments` (625,981 judgments) |
| data.collincountytx.gov `82ee-gbj5` | Imperva refused the TLS handshake | **built** `tx.collin.cad_building_permits` (117,576 permits) |
| fcmcclerk.com evictions | 13 monthly CSVs listed; robots.txt disallows `/storage/shared/*` | not used |
| broward.org index files | Cloudflare managed challenge (403) | not used |
| mydorway.dor.sc.gov | F5 bot-defense cookie check, hCaptcha | not used |
| dos.fl.gov Sunbiz | information pages reachable; downloads need the published shared login | not used (owner: stay phase 1) |
| api.us.socrata.com catalog | reachable | discovery only |
| catalog.data.gov | host reachable; `/api/3/action/package_search` now answers 404 | discovery only; the catalog API path has moved |

### Special-assessment and utility liens (2026-12-15, backlog P29)

New debt kinds `special_assessment` and `utility_lien` (config/debt_kinds.yaml,
docs/definitions.md). Discovery: the Socrata discovery API (`water lien`, `sewer lien`,
`utility lien`, `water liens`, `delinquent water`, `lien water sewer`, `solid waste lien`,
`trash lien`, `special assessment`, `sewer charges`, `water shutoff`, `water delinquent
accounts`, `assessment liens`, `direct assessments`, `lien certification`, `municipal liens`),
ArcGIS Online item search (`water lien`, `sewer lien`, `utility lien(s)`, `delinquent
utility`, `solid waste lien`, `stormwater lien`) and web search, for the buy states FL, OH,
LA, NY, NJ, IN, MI, GA, AL, TX, CA, NC, SC, PA. Each candidate's robots.txt was read first
with the project's user agent, one request at a time. None of the built sources is in a
match run (that is `matching/resolve.py`, the cross-linking session's).

Built:

| source_id | Publisher | Rows on 2026-12-15 | Debt kind |
|---|---|---|---|
| `ca.los_angeles.special_assessment_liens` | LA County Treasurer and Tax Collector, "TTC Secured Property Taxes Liens" (ArcGIS Online `Liens Secured Tax Roll`, weekly) | 2,431,389 parcels on the current secured roll, up to 25 direct assessments each, summed (AIN, agency, account, amount; no owner) | `special_assessment` |
| `oh.clermont.special_assessments` | Clermont County Auditor, Non-TIF Special Assessments (Socrata `77ey-nevf`, Public Domain) | 126,401 parcel-year-project rows, tax years 2016-2025 (owners, authority, amount) | `special_assessment` |
| `oh.clermont.delinquent_utility_assessments` | the same dataset, projects 'COUNTY DELQ UTILITY' and 'COUNTY DELQ UTIL BATAVIA VILL' | 9,758 rows, 2016-2025 (owners, parcel; amount printed 0.00, so none stored) | `utility_lien` |

Already in the lake inside a broader source (not split, to avoid counting a lien twice and
because both sources feed match runs):

| Where | Utility rows | Note |
|---|---|---|
| `ny.nyc.tax_lien_sale` (Socrata `9rz4-mjek`) | 89,037 notices with `water_debt_only` YES/Y (of 264,142) | NYC DEP water and sewer charges noticed for the lien sale. Splitting them into a `utility_lien` source means a `where` on this source and a change to the NY-NYC-LIENSALE run: for the owner and the cross-linking session. Last updated 2025-12-01; a data.gov copy of the listing calls it deprecated [UNVERIFIED on the portal]. |
| `pa.allegheny.tax_liens` (WPRDC) | 11,809 liens with `lien_description` 'Pgh Water & Sewer Tax Lien' ($7.9M face) | PWSA municipal claims docketed with the Department of Court Records; the description already says which. Same split question (PA run). |

Not built:

| State | Candidate | Reason |
|---|---|---|
| OH | Erie County Auditor special-assessment PDFs (`auditor.eriecounty.oh.gov/media/Publications/Special Assessments/...`, e.g. Sandusky water-sewer-storm and County delinquent water and sewer) | robots.txt `Disallow: /Media` (ISSG auditor site): read as covering `/media/` and not used. One file was fetched in the same command as robots.txt, before the rule was read, and deleted: a scanned certification letter. |
| OH | Muskingum County Auditor "Certified Special Assessments" PDFs (`/media/Special Assessments/`) | same ISSG robots.txt, `Disallow: /Media`: not fetched. |
| OH | Kent (Portage County) ordinance 2026-76 certifying delinquent water, wastewater, storm water and recycling charges | a council ordinance scanned to PDF (OCR text layer; its Exhibit A lists the properties), one new file a year: not a machine-readable list. |
| OH | Ashtabula County commissioners' resolution packets certifying delinquent sewer and water charges (ORC 6117.33) | one packet per resolution, no stable list or index; not fetched. |
| OH | Hamilton County Auditor settlement distribution (`2025_Municipalities.pdf`) | totals per special-assessment project, no parcels. |
| IN | Bloomington Utilities 'CBU Customer Delinquent Account Dataset' (Socrata `bzzd-26re`) | monthly counts and dollar totals only, no accounts or parcels. |
| IN | County tax-sale notices (Cass, Wabash, Randolph) | the certified list is on sriservices.com or by request, per the notices; not checked here. |
| PA | Philadelphia Water Revenue Bureau water liens | a name lookup on the city site, no bulk list; liens are docketed in the Common Pleas Locality In Rem index (court search). |
| FL | City utility liens (Port St. Lucie, Winter Springs, Tallahassee, North Miami, Sanford and others) | lien-search request services (fee per parcel), no published list; recorded utility liens are in the clerks' official records indexes, where loaded. |
| NY | NYC water-only lien-sale notices | already in `ny.nyc.tax_lien_sale` (above). |
| CA | Other counties' secured-roll direct assessments (sewer, trash and weed-abatement charges) | none found as open data beyond LA County by these searches. |
| LA, NJ, MI, GA, AL, TX, NC, SC | — | no machine-readable list of water, sewer or trash liens found by the searches above. In NJ and MI unpaid municipal utility charges are generally collected through the municipal tax sale or the tax roll [UNVERIFIED], so they may already sit inside tax-sale lists where built (`nj.north_bergen.tax_sale`, `mi.wayne.forfeited_property`) without being broken out. |

## Debt layers posted by map publishers already in use (checked 2026-12-28)

Every public service of the 2,346 ArcGIS Online publishers whose data is already loaded was listed,
with the 292 debt-type layers the public map catalogs had turned up. 657 layers not held had a
debt-type name; each was read by its columns, row count, date and place. Six are read:
`ne.douglas.tax_lien_auction`, `ne.douglas.county_tax_liens`, `in.delaware.tax_sale_results_2025`,
`in.delaware.tax_sale_history`, `ms.harrison.state_forfeited` and `ky.covington.foreclosure_cases`.
`mi.kalamazoo.forfeited_march_2026` is registered off: 75 of its 288 parcels have left the county's
later list. The two `in.delaware` ones are paused: their publisher bars
reproducing the 2026 edition without written permission. The rest, and why not:

| Layers | Why not loaded |
|---|---|
| Delaware County IN `Fall_Tax_Sale_2025` (701), `2024_TaxSalePropertiesWebPublish` (663), `TaxSaleList2023`, `2022_Fall_Tax_Sale` and their sold/unsold copies; St. Joseph IN `Tax_Sale_Properties_2025` (902), `Unsold_Tax_Sale_gdb`, `Certificate_Sale` | Earlier years of a sale list whose 2026 edition is loaded. They do not say what was paid since, so an old amount would read as an open debt. |
| Yavapai AZ `TaxSale_2024`, 2023; Cochise AZ lien and deed auctions 2022 to 2025; Albany County WY 2022 to 2025; Lake County CO lien layers 2021 to 2025; Forsyth NC `Delinquent_Tax_Parcels` (2024); Cuyahoga OH `DelinquencyUpdateTable` (2025); Kalamazoo MI 2023 | Same: a newer list from the same office is loaded. |
| Marion OH `DelinquentTax` (34,415, every parcel); Douglas CO `Treasurer_Tax_Liens`, `County_Held` and `Investor_Held` (1,394); Hot Springs AR `Housing_Liens` (763); Wyandotte KS 2026 tax sale (161); Louisville KY foreclosure copies; Stark and Logan OH; Mercer WV | Copies of a list already loaded. |
| Leon FL `UNPAID_TAXES` (12,890) | From February 2024, no amount owed. |
| Avalon PA `Delinquent_Properties` (1,931) | Parcel and address only: no owner, amount or year. |
| Boston MA `TaxTitle` (5,227, 2016), Macon-Bibb GA subsequent tax sale (441, 2019), Fulton GA (171, 2022), Lorain OH forfeited land (126, 2021), Ashtabula OH forfeited (96, 2019), Sarpy NE unsold (84, 2021), Lamar TX trustee parcels (84, 2021) | Four to ten years old: long since paid, sold or moved on. |
| South suburban Cook IL `SSMMA_Delinquent_Parcels` (36,660), `1_Year` and `3_Year_Delinquent` | A planning group's copies of the Cook County Clerk's delinquent search: sale years, no amount owed; two of the three bar redistribution. |
| Los Angeles CA `Liens Secured Tax Roll` (2,432,912) | Not debts: the direct assessments billed to every parcel on the tax roll. |
| Land bank and surplus land inventories (Nashville, Richland and Youngstown OH, Cleveland, Houston, Altoona, Hutchinson, Chesapeake, Covington, Utah DOT) | Land a government holds, not money anyone owes. |
| Eviction maps (San Diego, Minneapolis, South Bend, Indianapolis, Knoxville) | Tenants' addresses or counts, no judgment amount. |
| Bexar TX `Eviction_Points` (26,637, July 2026) | Judgment amounts and both parties, but posted from a student's account with no licence and no word on how it was made. Not loaded: ask the county for its own file. |
| Lake IN `Tax_Delinquent` and `Tax_Foreclosable` (516) | Holds columns licensed from a commercial parcel vendor. |
| Oswego NY `Tax_Sale_Database` (1,021) | Left out on the project owner's decision. |
| Carbon PA repository list | The host's robots.txt disallows it. |
| Small lists: Franklin, McPherson, Coffey and Atchison KS, San Juan, Sevier, Iron and Washington UT, Riverside CA, Whiteside IL, Scott IA, Tioga NY, Williams ND, Marion OR, Medina OH, Tuscaloosa AL; Orange CA sales 219 to 221 (72 to 189) | Too few rows, no owner, or land the county already holds. |

## County-run map servers already in use, searched for debt layers (checked 2026-12-29)

513 map servers named in this project's configs and source notes, read only as service lists:
368 listed services, 117 listed none or did not answer, 27 bar the path or a Claude agent in
robots.txt and were not opened, and one was not reached. Of the services with a
debt word in the name, four are built: `la.terrebonne.adjudicated_properties`,
`la.st_bernard.adjudicated_properties`, `ca.orange.delinquent_parcels` and
`pa.schuylkill.repository_parcels`. The rest, and why not:

| Layer | Why not |
|---|---|
| Trumbull OH, Baton Rouge LA, St. Mary's MD | the same lists are already held from another address |
| Iron UT tax sale 2026 (81 rows) | the debts are in `ut.iron.delinquent_taxes` |
| Mahoning OH land bank delinquents (25,464 rows) | certified delinquency years 1956 to 2021; a current list is held |
| Calcasieu LA adjudicated (954 rows) | no owner and no date; the number may be an assessment number, not proven |
| Terrebonne LA partial adjudications (392 rows) | heirs' shares, down to 1/80,000 of a lot |
| Polk, Renville, Pope and Dakota MN; Racine and Walworth WI | 1 to 32 parcels the county already owns, few or no names |
| Carbon PA repository 2022, New Castle DE sheriff sales 2018, Butler KS 2018, Newport News VA Hilton | old, or a part of a list already held |
| Schuylkill PA repository sales 2020 to 2024 | finished sales, no debt left |
| Wyandotte KS, Shasta CA, DeKalb GA surplus | need a login (left alone) |

### Layer names inside county map services, 2026-12-29

The search above read service names only. This one read the layer names inside 5,917 parcel, tax,
housing and planning services on 381 of those servers; ten more services failed and one server was
not finished. Only one debt list was new:
`ks.wyandotte.tax_sale_eligible`. The other debt-named layers are held already or are out:

| Layer | Finding |
|---|---|
| Craven NC, Baton Rouge LA, West Virginia (statewide), Trumbull OH, Pitt NC, Guilford NC, Newport News VA, DC, Stark OH, St. Louis MO, Augusta GA | held, some under another service address |
| DeKalb GA `DelinquentTax`, Lexington SC `DelinquentTaxParcels_2023`, Troy OH `DelinquentProperties`, St. Mary's MD `Tax_Sale` | the county's own newer list is held |
| Iron UT `Tax_Sale_2026_Parcels` (81, $76,821), Carbon PA 2019 and 2022 lists, Luzerne PA February 2023 sheriff sale (135) | small or past; the county's current balances or later lists are held |
| Bemidji MN `Unpaid Connection Charges` (190) | charges due if a lot connects or is annexed, not past-due debts |
| Greene MO delinquent lists | the lists bar any use the Collector has not authorized |
| Utah County UT excess-fund lists (2014 to 2024) | not loaded: the site allows copying "for personal or informational use"; the owner chose on 2026-12-29 to skip them |
| Weld CO county-held lien list (monthly workbook) | the site's notice: using its information "for personal or commercial purposes is prohibited" |
| Union NC, Baltimore County MD, Scott IA, Chatham NC, Kings and Madera CA, Carver MN tax sale pages | a bot wall answers instead of the page; not retried |
| Pennsylvania DOR Tax Lien Publication List (every state tax lien, statewide, monthly) | `mypath.pa.gov/robots.txt` disallows every path (read 2026-12-29); a ready letter is in `docs/records_request_kit.md` |
| Blount TN and Greene GA excess funds | the county gives its list by request only, or a law firm holds it |
| Levy FL tax deed surplus | robots.txt bars Claude by name |
| Newton and Walton GA excess funds | a bot wall answers instead of the page; not retried |
| Bartow GA (2020) and Habersham GA (2019) excess funds | the lists still posted are past the five years after which Georgia moves the money to the State |
| Montgomery TX delinquent tax roll (`mctotx.org`, Conroe; whole county, refreshed 2026-12-25) | the tax office's own site has no limits, but its files sit on `cms2.revize.com`, whose robots.txt allows PDF and Word files and disallows the rest, spreadsheets included (read 2026-12-29). A person can download "Delinquent Tax Roll - Summary" from the Property Tax Forms & Downloads page |
| Brazoria TX weekly delinquent roll (`brazoriacountytx.gov`) | the county's terms (updated 2026-09-16, clause 1(g)) bar any robot, scraper or manual process from extracting or copying data |
| Fort Bend TX "Weekly Delinquent File" | open (no robots or terms limit), but not late debt: all 451,092 rows of the 2026-11-16 file are 2026 bills due by 2027-02-01. Look again in March 2027 |
| Washoe NV delinquent list 2025-26 (`washoecounty.gov/treas/files/`) | the file answers 404 (2026-12-29); the county posts a new one each spring (NRS 361.565) |
| Warren OH delinquent tax list, Honolulu HI, Collier and Pinellas FL, Macomb MI | robots.txt bars Claude, by name or with every robot |
| Contra Costa CA, Manatee FL excess lists | a bot wall answers instead of the page; not retried |
| Galveston and Nueces TX, Leon FL, Providence RI, Sumner TN | the server answers 403 to us; not retried |
| Kern CA tax sale list and report of sale | the tax collector's site is open, but the policy it links to is on `kerncounty.com`, which refuses us, so its terms could not be read; the files were not opened |
| Davis UT 2026 tax sale results | open; minutes of a sale of a few parcels, sale prices only and no surplus stated: not built |
| Barnstable MA (town) tax title lists (`barnstable.gov`) | robots.txt bars Claude by name |
| Cape Girardeau MO tax sale list (`capecounty.us`) | the server answers 403 to us, robots.txt included; not retried |
| Jasper MO 2025 and 2026 tax sale surplus lists | open, but the files are scanned pictures with no text; only the 2024 file has text, and it is a printed ledger. Ask the Collector for the text version |
| MassGIS parcel layer behind `ma.statewide.parcels` (`Massachusetts_Property_Tax_Parcels`) | answers "Item does not exist or is inaccessible" (2026-12-29): the stored copy stays, but its next refresh fails until a new public address is found |
| Paulding GA excess funds list | the file still posted was made on 2013-12-31, past the five years after which Georgia moves the money to the State |
| Rockdale GA excess funds list (2026-12-01) | open, but the file is two scanned pictures with no text |
| Madison GA excess funds list | on Google Drive only, not on a county site: not read |
| Buchanan and Taney MO, and the Camden and Miller MO collector sites | robots.txt bars Claude or every robot from the site |
| Springfield MA lien search, Brockton MA tax taking notice, Daviess MO tax sale notice | the pages or files answer 404 (2026-12-29) |
| Cambridge MA tax taking notices | one file per house; the folder that lists them closed the connection and was not retried |
| Fairhaven MA tax title page, Ann Arbor MI (`a2gov.legistar.com`) | a bot wall answers instead of the page; not retried |
| Carroll MD tax sale notice 2026 | one page of rules, with no list of properties |
| Cuyahoga OH Clerk of Courts excess funds lists (`cuyahogacounty.gov`) | the county's site answers "Request Rejected", robots.txt included; not retried, and no other host of the county's was used instead. A person can open the clerk's "Excess Funds" page and save the lists |
| Butler OH clerk (`butlercountyclerk.org`), New Bedford MA, Guernsey OH | a bot wall or 403 answers instead of the page; not retried |
| Wyoming PA upset sale and repository lists (`wyomingcountypa.gov`) | the site's terms let visitors view and print "for personal use" only |
| Nebraska county treasurers' 2026 delinquent lists (Buffalo, Clay, Gage, Nemaha, Polk, Richardson, Wayne, Wheeler ...) | not needed: `ne.dor.delinquent_real_property` is the State's 2026 list of the same parcels and holds 91 of 93 counties (none from Keya Paha or McPherson) |
| Dracut MA tax taking notice | six houses, in a font that does not decode to text: not built |
| Littleton MA 2026 tax taking | a scanned picture with no text; the town's tax title list is loaded |
| Iowa: Cerro Gordo, Marshall, Muscatine, Jackson, Iowa County, Marion, Wapello | their tax sale pages post the sale rules only; the lists are printed in newspapers |
| Adams CO "Endorsement List" (1,146 certificates, xlsx and csv) | not loaded: it prints the current year's unpaid tax once per certificate, so the same bill repeats and overlaps `co.adams.unredeemed_tax_liens`, which has each certificate's balance |
| Teller CO county-held liens (12/11/2025) | a scan with machine-read text (dates and prices broken up) and no printed total to check it against |
| Pima AZ treasurer (`to.pima.gov`, no robots.txt, no terms) | the "Expiring Liens" notice of 2026-12-05 lists none; its other files are forms, statistics and tax rates. Read the notice again each month |
| Pasco FL lands available for taxes (2026-10-28) | two parcels, no owner names: not built |
| Gila AZ treasurer | robots.txt bars Claude by name |
| Apache AZ, Santa Cruz AZ treasurers; Knoxville TN; San Benito CA; Calcasieu LA | a bot wall or 403 answers instead of the page; not retried |
| Bell, Hood, Bee, Jackson TX district clerks' excess proceeds | no list found on an official site (two searches, 2026-12-29) |
| Los Angeles County CA excess proceeds lists (`ttc.lacounty.gov`, 2018 to 2026) | robots.txt allows the files, but the Terms of Use (6, Limitations on Use) bar spiders, robots and "intelligent agents"; read 2026-12-29, no list downloaded. A person can save the PDFs in a browser |
| Sumter FL clerk surplus funds list (`sumterclerk.com`) | robots.txt bars Claude by name |
| Lucas County OH clerk of courts unclaimed and excess funds PDFs (July 2025, May 2026) | scans with no text. The Auditor's spreadsheet of the same money is loaded: `oh.lucas.foreclosure_excess_funds` |
| Clay MO tax sale sold lists (`claycountymo.tax`, xlsx, 2024 to 2026) | robots.txt allows them, but the Terms of Service page redirects to itself forever and cannot be read; no list downloaded |
| Hillsborough FL tax deed surplus | no file: the clerk's site points to a search application |
| Stark OH Treasurer "Unclaimed and Excess Funds" kiosk (`scwebnet.starkcountyohio.gov`) | open to try: a free name search with a "Foreclosure" category, no CAPTCHA, terms only bar overloading the site. It is a form post tied to a session, which no adapter here does yet (one test search answered 404) |
| Summit OH Fiscal Office unclaimed items (6,970-page PDF, 50,714 items, 2026-12-04) | mostly small refunds; no foreclosure section and only one item marked excess funds from a civil case. Not loaded |

## Owner parcel layers looked at and not used (ArcGIS Online sweep, 2026-12-23)

| State | Candidate | Reason |
|---|---|---|
| CA | San Luis Obispo parcel layer with owners | its licence text (ParcelQuest data) forbids this use. |
| VA | Madison County parcel layer | marked "For Internal Use Only". |
| GA, PA, SD, SC, OK, KS | Hall and Troup GA, Beaver PA, Lawrence SD, Chesterfield SC, Pittsburg and Muskogee OK, Osage, Logan and Cloud KS | the only layer with owners sits in a vendor's or consultant's account, not the county's. |
| CA, MI, VA | Tuolumne and Yuba CA, Delta and Leelanau MI, Hampton VA | copies in a student's, association's or university's account. |
| MI, PA, OK | Marquette MI (2023), Lackawanna PA (2018), Payne OK (2016), Calhoun MI (August 2024) | stale owners. |
| SC | Fairfield | the layer has no owner names. |
| MI, MO, UT, KS, NC, TX | Midland MI delinquent (273) and foreclosures (14), Franklin MO tax sales 2023 and 2024, Sevier UT, McPherson, Harvey and Franklin KS, Burke and Rocky Mount NC, Paris TX | tax-sale layers of a few rows, or years old. |

### Judgments, tax warrants and code liens, free bulk pass (2026-12-22)

(The lists built in this pass and the ones below reached main on 2026-12-28. The match runs named
with them were not carried over: until `equity.matching.resolve` lists them, no run reads them.)

Built: `ar.hot_springs.housing_liens` (City of Hot Springs demolition and lot clean-up liens,
by Garland CAMA key looked up to the statewide parcel id; run AR) and `tx.longview.code_liens`
(City of Longview liens by Gregg / Harrison CAD property id; run TX-GREGG). Neither names the
debtor: the match run names the parcel's owner of record.

Not built:

| State | Candidate | Reason |
|---|---|---|
| IL | IDOR delinquent taxpayer list | `revenue.state.il.us/robots.txt` is `Disallow: /`. |
| IL | State Tax Lien Registry | a search portal. |
| WI | DOR delinquent taxpayer list and top 100 | the JSON data host `ww2.revenue.wi.gov/robots.txt` is `Disallow: /`. |
| KS | DOR Warrants on Web | the page is gone (404); warrants now point to the court case search (a portal). |
| CT | DRS 90-day delinquent list | by email request only. |
| CO | DOR delinquent list | not published online. |
| MN | DOR posting lists | revoked sales-tax permits, liquor and cannabis postings: no amounts, not liens. |
| IN | DOR delinquent businesses | revoked retail merchant certificates only; DOR says it publishes no other tax-debt list. Warrants are on INcite (subscription). |
| MS | State tax lien registry | search or subscription. |
| NJ | Division of Taxation "Top Debtors" PDFs (individual and business: docketed certificates of debt with DJ numbers and amounts) | the PDFs are dated 2019-08 and 2020-01 (stale) and carry no address (grade C at best); the layout breaks DJ numbers and names across text runs. Not built. |
| MO | Child-support lien list | VIN only (already noted). |
| TX | TDHCA manufactured-home tax liens | robots.txt `Disallow: /`. |
| TX | Tyler 'Unpaid Liens' (ArcGIS) | 47 rows, a one-off. |
| TX | Longview 'Delinquent Accounts (Gregg)' and 'Lien Property WebMap' layers | delinquent property tax accounts and older copies of the lien layer with owner names; tax roll data already covered by the CAD sources, and the built layer is the current lien list. |
| KY | Hopkinsville 'LienProperty' (509 liens, 2026, owner names and amounts) | publishing org not confirmed as the City from the item, no use terms, and no Christian County parcel layer to tie it to. Worth a second look. |
| KY, AZ, FL | Covington, Coolidge, Ocala, Bay County lien layers | tiny or not edited since 2024. |
| NC | Raleigh 'Active Assessments' (865 special-assessment accounts) | last edited 2024-02. |
| NC | Mecklenburg delinquent tax lists (widen.net) | `Content-Signal: use=reference`; property taxes already covered. |
| CO | Adams County county-held lien PDF | account ids only. |
| IL | Chicago 'Employee Indebtedness to the City' | not a property debt; employees' debts. |

### County treasurer delinquent tax lists, open-data pass (2026-12-23)

Socrata catalog, ArcGIS Online and Hub searches (delinquent, tax sale, tax lien, by state for
AR, IA, IN, KS, KY, MN, MS, NC, OK, SD, TN, TX, WI, WV) turned up nothing new beyond configured
layers. Built from county sites:

- `wi.wood.delinquent_taxes`: Wood County WI Treasurer's monthly delinquent real estate file
  (CSV text, 1,418 parcel-year rows on 881 parcels, tax years 2020-2025, $2.41M), parcel-linked
  to `wi.statewide.parcels` (150/150 sampled), in a new `WI-COUNTIES` run with
  `wi.wood.transfer_returns` as its deeds. The file's link is an opaque FileID told apart from
  its PDF twin only by the link text: new lien option `link_from.text`.
- `wi.milwaukee.delinquent_personal_property`: City of Milwaukee Treasurer's delinquent personal
  property accounts (CKAN .xlsx, CC-BY, 2,349 accounts, levy years 2020-2024, $0.66M), owed by
  the business assessed, in the `WI-MILWAUKEE` run by name and mailing address.

Not built:

| State | Candidate | Reason |
|---|---|---|
| IA | Scott County tax sale lists (.xlsx) | still a Cloudflare challenge (403) on the page and robots.txt. |
| IA | Polk, Johnson, Grundy, Ida, Hardin and other Iowa Treasurer tax sale lists | PDF or newspaper proofs only (Polk links terms, no list). |
| OK | Oklahoma County Treasurer active resale list (HTML) | the 2026 resale is complete; the page lists no accounts. Recheck before the 2027 resale. Other counties' resale lists are PDFs on oktaxrolls.com (a vendor host). |
| KY | Kenton County Clerk weekly delinquent bills | the clerk charges $0.10 per delinquency record exported (the office sells the data). |
| KY | Boone County Clerk tax sale information | PDFs only. |
| NC | Nash County delinquent tax list | a PDF. |
| NC | Wake County tax foreclosure page | four properties, account links only. |
| MN | Anoka, Goodhue, Redwood, Dakota, Washington delinquent lists | newspaper notices and PDFs only. |
| TN | Lawrence, Campbell trustee and clerk lists | PDFs only. |
| KS | Johnson County Treasurer | says it keeps no public list; auction lists only about 30 days before a sale. |
| TX | Henderson County delinquent roll | the linked document answers 404. |
| MS | County tax sale lists | on GovEase or newspaper PDFs; no county file found. |
| NE | Adams County 2026 tax sale list (.xlsx, 317 parcels) | the same parcels are in `ne.dor.delinquent_real_property` (statewide, February). |
| IL | St. Clair County Treasurer delinquent real estate | files are under `/Portals/`, which robots.txt disallows. |
| WI | Oconto, Fond du Lac delinquent files | sold ($35, $100). |

### Wisconsin county delinquent tax lists, Ascent Counter Book pass (2026-12-23)

Thirteen WI counties serve Ascent Land Records' 'Counter Book' (Delinquent Property Tax
Report: a ReportViewer report, run countywide and exported as Excel, no login; disclaimers are
accuracy-only, robots.txt 404). New lien option `report_viewer` (postbacks, then the export
link, one session cookie) and `report_sections` (drops the totals block). Built, parcel
number = `wi.statewide.parcels` PARCELID, in the `WI-COUNTIES` run: `wi.calumet`, `wi.clark`,
`wi.lincoln`, `wi.manitowoc`, `wi.marathon`, `wi.ozaukee`, `wi.trempealeau` (dashes removed)
and `wi.walworth` `.delinquent_taxes`. Manitowoc's disclaimer page has a heading and no text.
Sauk and Shawano print the parcel number without the municipality code; `section_field`
keeps each row's municipality heading and the pin's `prefix` map puts the code before the
number (`wi.sauk` and `wi.shawano` `.delinquent_taxes`; 149 and 150 of 150 sampled join). Each
map was built only from parcels both sources show in the same municipality (statewide
PLACENAME): 38 and 36 codes, the WI DOR town/village/city codes.

Not built:

| State | Candidate | Reason |
|---|---|---|
| WI | Columbia Counter Book | the heading's 5-digit municipality code, a dash and the printed number is the statewide TAXPARCELID (472 of 475 parcels), but PARCELID, the key the layer is read by, is Columbia's internal 7-digit number, which the report does not print; 0 of 150 sampled join. |
| WI | Winnebago Counter Book | towns, villages and Omro take a heading prefix (18 codes), but Oshkosh and Neenah print the id without its trailing zeros (right-padded to 11 digits) and Menasha with two digits swapped ('7010073' for '710007300'); prefix and padding join 128 of 150 sampled (88% of all parcels), short of 90%, and the Menasha swap is a rewrite, not a lookup. |
| WI | Menominee Counter Book | 100 of 150 sampled parcel numbers join after the leading zero is dropped (128 of 187 parcels). The 59 others have no statewide row; the layer lists 2,257 tribal parcels as PARCELID 'TRIBAL' with no id, so none of the 59 can be shown to be tribal or trust land. |
| WI | Polk County 'Tax Data and Delinquent Reports' | a SharePoint folder that redirects to a Microsoft login. |
| WI | Burnett 'Delinquent Parcels' (DocumentCenter) | the host resets the connection; the county's DocumentCenter lists are PDFs. |
| WI | Waushara delinquent parcel listing (municipalone.com) | 403 to plain requests. |
| WI | Wood County Ascent (landrecords.co.wood.wi.us) | 403; Wood is built from the Treasurer's file. |

### More county delinquent tax lists: Ascent /LandRecords servers and Trumbull OH (2026-12-23)

Ascent Land Records also runs under `/LandRecords/` (not `/AscentLandRecords/`) on hosts named
`ascent.<county>countywi.gov` / `.gov` / `.org`, which the earlier pass did not probe. Built,
same Counter Book report and options, `WI-COUNTIES` run, parcel number = `wi.statewide.parcels`
PARCELID (150-parcel samples): `wi.marinette` (150/150), `wi.oneida` (147), `wi.vilas` (147),
`wi.lafayette` (all 150 parcels; `/AscentLandRecords/`), `wi.iron` (municipality heading
prefix, 12 codes) and `wi.racine` (heading prefix, 18 codes; City of Racine ids drop four
leading zeros; the old 'Town of Raymond' and 'Town of Yorkville' headings carry certificates
issued before those towns became villages, and their parcels are under the village codes)
`.delinquent_taxes`. Disclaimers are accuracy-only; robots.txt answers 404 on each host.

`oh.trumbull.delinquent_taxes`: Trumbull County GIS 'Tax Delinquent Parcels' layer (parcels
owing $1,000 or more, from the Treasurer's file of 2026-11-19), found by ArcGIS Online search;
150/150 sampled parcel numbers are `oh.statewide.parcels` LocalParcelID. `OH` run.

Not built:

| State | Candidate | Reason |
|---|---|---|
| WI | Eau Claire Counter Book (`ascent.eauclairecounty.gov/LandRecords`, 1,019 certificates on 613 parcels, $1.93M) | prints the 19-digit tax parcel number, the statewide TAXPARCELID; PARCELID, the key the layer is read by, is the county's internal 9-digit number, which the report does not print: 0 of 150 sampled join (as Columbia). |
| WI | Bayfield, Pierce, Polk, Kenosha Ascent hosts | answer, but the Counter Book report page is not served (404 or 403). |
| WI | Marinette, Oneida, Racine, Vilas at `/AscentLandRecords/` | 404: the app is under `/LandRecords/` (built). |
| OH | Trumbull 'Tax_Delinq.csv' table in the same service (22,127 rows, every amount) | its columns are shifted (the parcel number sits under district_name, the owner under lender_id); the $1,000-and-over layer is read instead. |
| OH | Washington Township (Montgomery County) 'Twp Tax Delinquencies 08_26' (340 parcels) | a township fire district's copy of county treasurer data for one township; not the publisher. |
| PA | Centre County 'TaxDelinquency' / upset sale layers | 8 and 40 rows, last edited 2026-07. |
| LA | Bossier City 'Adjudicated_Property' (157 parcels) | adjudicated to the city: the debtor no longer holds title; small. |
| TX | City of Tyler 'Delinquent Properties' (468) | re-checked and built the same day: `tx.tyler.delinquent_properties` (next section). |
| FL | Hernando County county-held certificates (BIDCERAUTO.TXT) | served only by anonymous FTP; adapters read HTTP. |
| IN, CO, KS, MS, MO, CA, FL | Delaware IN unsold, Lake CO 2026 lien sale, Wyandotte 2026 tax sale, Harrison MS auctions, St. Louis County post-third, LA County defaulted, Miami-Dade waste judgments layers | already configured (same layers or their successors). |

### Ohio county delinquent lists, Tyler TX and remaining Ascent counties (2026-12-23)

Searched: ArcGIS Online (titles and text 'delinquent', 'delinquency', 'delq', 'dlq',
'forfeited', 'tax due', 'back taxes'; and every ArcGIS Online org found for 'County Ohio parcels'
and 'County Ohio auditor', 87 counties, for services named delinquent/delq/dlq/forfeit/tax),
county ArcGIS Server roots probed under 15 host patterns (12 answered: Adams, Auglaize, Erie,
Fairfield, Holmes, Lake, Licking, Marion, Ottawa, Tuscarawas, Warren, Wayne; layers and fields
scanned for delinquent/amount-due columns), and the auditor real estate platform that serves
Geauga's list (`/DelinquentList/Polsub`, CSV export) under 30 host patterns. Built:

- `oh.marion.delinquent_taxes`: Marion County Auditor's Office ArcGIS Online layer
  'DelqTaxDownload' (2,523 parcels, $8.56M, years delinquent, foreclosure and prosecutor
  referral status); 150/150 sampled PINs are `oh.statewide.parcels` LocalParcelID. `OH` run.
- `oh.tuscarawas.delinquent_taxes`: Tuscarawas County Auditor delinquent land list CSV
  (619 real property parcels, $2.03M, tax year 2025; manufactured-home rows dropped); 147/150
  sampled, dashes removed. `OH` run.
- `tx.tyler.delinquent_properties`: City of Tyler 'Delinquent Properties' (438 accounts on
  438 parcels, $3.30M, 5 to 40 years delinquent; no owner name: the parcel's owner of record);
  150/150 sampled Smith CAD ids are `tx.statewide.parcels` PROP_ID. New `TX-SMITH` run.

No Wisconsin county beyond those configured or already tried serves the Ascent Counter Book
(72 counties, 15 host patterns, `/LandRecords/` and `/AscentLandRecords/`).

Not built:

| State | Candidate | Reason |
|---|---|---|
| OH | Logan, Fayette, Holmes, Morgan, Ottawa, Seneca, Greene auditor Delinquent List exports | the export answers with the header row only (no rows) on 2026-12-23. Greene is loaded from its GIS layer. |
| OH | Belmont and Knox auditor Delinquent List | the list redirects to a disclaimer page that must be accepted first (click-through): not used. |
| OH | Brown, Clinton, Muskingum, Erie auditor sites (same platform) | no Delinquent List page (redirects to the home page). |
| OH | Lucas Auditor 'Vacant Delinquent >$100' (705 parcels, tax year 2025) | vacant parcels only, last edited 2025-11-14: a planning subset, not the delinquent list. |
| OH | Miami County 'Delinquent Properties' (868) and parcels 'Delinquent' column (534 of 54,002) on the City of Troy's server | a city's copy of county data with no date; the county publishes no list. |
| OH | Logan 'Delinquent Parcels' (services7, 2026-06) | published by a sewer district's account, not the auditor or treasurer; the auditor's own export is empty. |
| OH | Logan 'Delinquent_Parcels' (services9) | token required. |
| OH | Williams County 'Delinquent Property Tax' / 'Delinquent Special Tax' layers (26,262 parcels) | last edited 2023-03-22: not current. |
| OH | Montgomery 'DelinquentParcels' 2021-2022 layers, Muskingum '2020DelinquentPar' | 2020-2022 snapshots: not current. Montgomery's Treasurer offers a search tool only. |
| OH | Marion 'DelinquentTax' Master List (34,414) and mcogis 'Delinquent_Foreclosure_Dashboard' / 'Delq_Parcels' (34,650) | the whole county parcel file with a land-bank program's working columns (contacts, notes); the Auditor's delinquent-only layer is read instead. |
| OH | Ashtabula, Union delinquent tax lists | PDF (newspaper proof) or page no longer served. |


### Code-enforcement, demolition, nuisance, weed and utility liens, catalog pass (2026-12-23)

Discovery through catalog APIs only: the Socrata discovery API (`lien`, `liens`, `code
enforcement lien`, `demolition lien`, `nuisance abatement`, `weed lien`, `water lien`,
`abatement lien`, `mowing lien`, `municipal lien`, `special assessment lien`, `lot clearing`,
`abatement`, `utility liens` and others), ArcGIS Hub dataset search (the same terms, first 500
hits for `lien`, `liens`, `demolition`, `mowing`, `abatement`) and the ArcGIS Online search API
(title and tag searches, items modified 2025-2026). Each candidate was read live (fields, row
count, latest row, publisher, licence, robots.txt).

Built: `mo.independence.code_assessment_liens` (City of Independence MO code-enforcement,
vacant-structure and dangerous-building special assessments, which the City states are
"collected as a lien on the property": 391 parcels, 442 cases, $331,516 current balance on
2026-12-23, by Jackson County APN = `mo.jackson.parcels` PARID without dashes, 150/150; creditor
the City as publisher; no date published, so dated as read; MO run, weekly listing snapshot).

Not built:

| Candidate | Reason |
|---|---|
| City of Tyler TX "Unpaid Liens" (ArcGIS Online, edited 2026-07) | 47 parcels with a total lien amount by Smith CAD id, but the layer and item do not say what the liens are for (demolition, mowing, paving or other): not classifiable without inference. |
| City of Denton TX "LienDataAGO_gdb" (mowing liens: admin charge, mowing cost, county recording number) | Last lien filed 2024-09-27, layer last edited 2025-01: no 2025-2026 rows. |
| Hopkinsville KY "LienProperty" (City GIS account, edited 2026-03; 509 parcels, Year 2026, Amount_Due) | No description: the kind of lien (city tax bill or code charge) is not stated. |
| City of Thomasville NC "Geocoded_Liens" (lot cleaning and demolition liens) | 66 rows, latest 2024-03; address only. |
| City of Boynton Beach FL "Active Liens version 2" | Code case ids and addresses only: no date or amount, edited 2024-11. |
| Coolidge AZ "Property_Liens" | 232 polygons with no parcel id; latest lien 2024-12. |
| Ocala FL "Lien_Data_Update" | A 2018 planning extract of code-lien parcels. |
| Paducah / McCracken KY "Liened and Condemned Properties" | The layer holds no rows. |
| City of Decatur IL "Liens" (code enforcement) | The service on maps.decaturil.gov does not answer; item last modified 2023. |
| NYC DOF "Property Charges Balance" (`scjx-j6np`) | Outstanding balances by generic charge code (CHG, SAC, SAF ...) whose meaning is only in an attached data dictionary; HPD emergency repair charges are already loaded (`ny.nyc.hpd_omo_charges`, `ny.nyc.hpd_hwo_charges`). |
| San Jose CA "Weed Abatement Lots", weed-abatement survey and inspection layers (Fresno, Merced, Elk Grove, Hemet, Temecula, San Bernardino County) | City-owned lots or inspection records, not liens. |
| Lawrence KS, Raleigh NC, Houghton Lake MI special-assessment layers | Improvement-district assessments, not code, demolition, nuisance, weed or utility charges. |
| Bloomington IN delinquent utility accounts (`bzzd-26re`) | Monthly counts only (as before). |

## Public map catalogs, searched by record type (2026-12-28)

`equity.discovery` now looks for owners, deeds, mortgages, liens, judgments and releases as well as
sales and tax debts, in ArcGIS Online, Socrata and data.gov, and ranks a find by the gap it fills.
Loaded from the first runs and from the 174 tax-debt map layers found by hand: `la.caddo.parcels`,
`pa.allentown.parcels`, `va.fairfax_city.parcels`, `oh.washington_twp_montgomery.delinquent_taxes`,
`oh.fulton.property_sales`.

| Layer | Why not loaded |
|---|---|
| King County WA "Parcel Sales Last 3 Years" (114,242 sales with seller and buyer) | The county gives the same sales as a file only after an acknowledgement under RCW 42.56.070(9) (no commercial use of a list of individuals). The map layer does not ask, but the rule is the same: the owner decides after a legal read |
| Snohomish County WA "Recent Property Sales" (22,473) | The sale date is printed as a month ('Jan-2025'), with no seller or buyer: a day would be a guess |
| Guam "25 Tax Roll 26 Parcel Layer" (26,000 parcels with owners; Tax_Due is the year's bill, not a debt) | The configs cover the 50 states and DC, and no debt list held is in Guam |
| Clark County OH "Mortgage Codes 900 to 904" (2,635) | The company paying the tax bill, by code: not a recorded mortgage |
| Emporia KS tax parcels (9,283 with owners) | Kansas bars selling to people on a list of names taken from public records (K.S.A. 45-230): the owner decides, with `20079` |
| Boynton Beach FL "Active Liens version 2" (819) | November 2024 copy: address and case number, no amount, owner or parcel number |
| North Dakota special assessment maps (Napoleon, Mandan, Hazelton, Turtle Lake), Houghton Lake MI | District maps by engineering firms: a planned charge per lot, not a debt |
| Hopkinsville KY, Hot Springs AR and Independence MO city liens | Already configured on other branches (`ky.hopkinsville.city_liens`, `ar.hot_springs.housing_liens`, `mo.independence.code_assessment_liens`) |
| Frederick County VA delinquency map; Lawrence County PA sheriff sale and repository maps | robots.txt disallows the service |
| Harris County TX "TaxSales_ALL" | Needs a login token |
| Yavapai AZ tax sale parcels, Crow Wing MN tax forfeit, Jackson MO tax foreclosure sale, Lafayette LA adjudicated (LEDA), Ottawa MI sales | Listed in the catalog; the service no longer answers |
| Delinquent Property Tax / Special Tax (26,262 rows, ArcGIS user bfritsch) | A March 2023 copy by a private account that does not name its county |
| City of Spartanburg SC "TaxSale_Properties_2026" (189) | Column names lost (`L0Tax_S_38`): which column is the amount is a guess |
| Gregg County TX "Delinquent Accounts" (403, City of Longview) | No amount, year or account: only that a parcel is on a list |
| Clarksville IN 2025 delinquent (35), Cochise AZ over-the-counter tax deeds (18), Northampton PA repository (47), Eaton MI (11), Stearns MN (8), Marquette WI (4), Aitkin MN (15), Racine WI (1) | Too few rows for a loader of their own; most are government-owned after foreclosure |
| East Baton Rouge LA adjudicated, Caddo Parish adjudicated | The adjudicated parcels are already held (`la.*.adjudicated_property`) or are a filter on the parcel layer |
| Water-rights "adjudication" maps, research and story maps, NG911 and drawing "repositories" (the other 110 or so) | Not tax or court debts |

ArcGIS Hub's own search is a copy of ArcGIS Online with a 60-second crawl delay, and OpenDataSoft's
robots.txt disallows its API: neither is searched.

## Counties with no debt list, checked 2026-12-28

Built: `sc.florence.delinquent_tax_sale` (717 parcels and 263 mobile homes),
`mt.stillwater.delinquent_taxes` (636 accounts, $638,639.05), `mt.sanders.delinquent_taxes`
(208 accounts, $342,513.96), `mt.gallatin.delinquent_taxes` (1,575 parcels, $5,661,376.24),
`sd.lawrence.delinquent_taxes` (408 parcels, $1,013,059.93) and `tn.weakley.delinquent_taxes`
(498 receipts, $192,877.50).

| County | What it posts | Why not |
|---|---|---|
| Johnston NC | Delinquent tax file as of December 1, 2026 (`/files/taxoffice/`) | robots.txt disallows `/files/` |
| Cumberland NC | Delinquent tax page | robots.txt names ClaudeBot and disallows `/` |
| Solano CA | Power-to-sell parcels (PDF) | robots.txt disallows `*.pdf` |
| Carbon UT | Tax sale notices, 2023 to 2026 | robots.txt disallows `/wp-content/`, where the files are |
| Ida IA | 2026 publication list on iowatreasurers.org | robots.txt names ClaudeBot and disallows `/` |
| Muscogee GA (Columbus) | Tax sale list with owner, taxes and opening bid, as a page table | Empty between sales on 2026-12-28; worth another look before a sale |
| Oconee SC | Sale list | Taken down after the November 9, 2026 sale |
| Redwood MN | 2026 delinquent list | The file is gone from the county's new site |
| Marin CA | Power-to-sell notice of 2024 | Two years old; no sale scheduled |
| Davis UT | Minutes of the May 2026 sale | Results of parcels sold, not a list of debts |
| Saline KS | Tax foreclosure petition list (120 items, updated November 10, 2026) | The site answers its pages with a bot check ("Just a moment..."), so its terms cannot be read |
| Buffalo NE | 2026 delinquent tax list | The site's disclaimer prohibits commercial use without the county's written consent |
| Greene MO | 2026 tax sale delinquent property list | The list says "for research purposes only" and prohibits any use the Collector has not authorized |
| Pierce WA | Foreclosure parcel list with owners and tax owed | Taken down after each sale; the 2027 list is due by the end of August 2027 |
| Mayes, Bryan, Beckham OK | June 2026 resale notices on oktaxrolls.com | The resale is over: parcels were redeemed or sold |
| Flathead MT | Delinquent real estate and personal property tax lists | robots.txt bars `/smbstorage`, the folder both files are in |
| Glacier MT, Newton GA | Delinquent tax lists | The sites answer 403 to every request, robots.txt included |
| Knox TN | Tax Sale 25 results and confirming decree (June 2026) | Results of parcels sold, not a list of debts; the next sale's list is published when the court sets a date |
| Warren OH | Auditor's 2026 delinquent tax list | robots.txt bars ClaudeBot by name from the whole site |
| Dodge WI | October 2026 in rem petition (48 parcels) | The page answers with a bot check |
| Arlington VA | Delinquent real estate, business and vehicle tax lists (December 7, 2026) | The site's terms allow downloads "for non commercial, personal use only" |
| Gloucester VA | Delinquent tax lists as of June 30, 2026 | The host the files are on answers 403 to every request |
| Carver MN, Pennington MN | Delinquent tax pages | The sites refuse the request |
| Gooding ID | Pending tax deeds, 3 parcels | The deadline passed on May 18, 2026 |
| Hawkins TN | Chancery Court delinquent taxes | Only on CitiSen Portal, skipped by the owner |
| Roane TN, Bonner ID, Clark ID | Tax sale pages | No list posted on 2026-12-28 |
| Oglala Lakota SD | Delinquent tax list | robots.txt bars ClaudeBot and anthropic-ai from the whole site |
| Brown SD | Notice of delinquency (December 1, 2026) | Only in a newspaper; none linked from the treasurer's page |

## Owner lists for the 15 tax debt lists that had none (2026-12-28)

Found and loaded: `pa.cambria.parcels`, `pa.scranton.parcels` and, from the Virginia commissioners'
"View Property Cards" and treasurers' ticket searches (`equity.adapters.va_property_cards`),
`va.buchanan.property_cards`, `va.cumberland.property_cards`, `va.sussex.property_cards` and
`va.surry.parcel_owners`. Not found, or not usable:

| Place | Looked at | Why not |
|---|---|---|
| Giles VA | the treasurer's Real Estate Public Inquiry and the property card search | the lookup answers "options are currently unavailable" and the cards HTTP 500 (2026-12-28); a setup like Surry's (accounts to 14,500) would read it once it is back |
| Lehigh PA | the county's `ATestParcel` layer (135,974 owner points, updated monthly) | the item's licence: "For use in Lehigh County Domains only". A 2024 copy in a county intern's account comes from the same layer and was not used |
| Wayne PA | the county's `TaxParcels` layer (57,602 parcels with owners) | the GIS Data Terms of Use bar querying its map services from any script, and list only address points and road centerlines as open |
| Armstrong PA | ArcGIS Online, the county's site | no county layer; `Kiski_Parcels` (2018, a private account) asks for a token. No free assessment search found |
| Lackawanna PA outside Scranton | `lackawanna_county_pa_parcels` (a vendor's account) | asks for a token. Scranton's own layer covers the city's list |
| Caroline and Howard MD | opendata.maryland.gov's SDAT files, ArcGIS Online | the state's open data leaves owner names out; the SDAT search site, which has them, forbids automated collection |
| Tillamook OR | ArcGIS Online, query.co.tillamook.or.us/PSO | only Bay City's 1,823 taxlots, in a student's account; the county's property search needs a browser running its JavaScript |
| Cumberland TN | `CumberlandCoParcels_0423` (65,395 parcels with owners), the state's assessment site | the layer is in an unnamed person's account with no licence or source; assessment.cot.tn.gov answers 403 |

## Pilot counties: unpaid property tax, checked 2026-12-30 and 2027-01-01

Property tax is paid ahead of a judgment, so a parcel's unpaid tax comes off its equity first.

| Place | What it posts | What we do |
|---|---|---|
| Westchester NY | No county list: each city and town enforces its own taxes | See the cities and towns below |
| Mount Vernon NY | Every property two or more years behind, December 18, 2024 (660 rows, owner and amount) | **Built**: `ny.mount_vernon.delinquent_taxes` |
| Mount Vernon NY | 2026 foreclosure petition; September and December 2025 lien sale lists | Not read: the same liens under the same serial numbers. The petition prints no amount |
| Yonkers, Greenburgh, Rye city, Harrison, Lewisboro, Ardsley, Dobbs Ferry NY | Not known (search shows a 2023 Lewisboro petition) | The sites turn every automated request away |
| Sleepy Hollow NY | Tax Lien Sale 2025: about 45 properties, $337,937.19, scanned May 13, 2025 | Not read: a picture with no text layer, and no OCR is used. No 2026 list posted |
| Hastings-on-Hudson NY | A Tax Liens workbook, linked from its tax page | Not read: it is kept on SharePoint, whose robots.txt is `Disallow: /` |
| Mount Kisco NY | March 2026 petition | Not read: one property, last day to redeem September 17, 2026. Other balances by telephone only |
| Tarrytown NY | Notice of its March sale | No list posted: it is kept in print at the treasurer's office |
| Peekskill NY | A 2026 petition is reported in the press; the city sends its list to people who sign up | No file linked from the pages read |
| Town of Rye NY | January 2025 petition | The page is gone |
| White Plains NY | Properties the city already took for taxes (December 5, 2025); the lien sale runs in a newspaper | Not read: the city's own lots, no one's debt |
| New Rochelle; Bedford, Cortlandt, Eastchester, Mamaroneck, Mount Pleasant, New Castle, North Castle, North Salem, Pelham, Scarsdale, Somers, Yorktown; villages of Briarcliff Manor, Buchanan, Croton-on-Hudson, Irvington, Larchmont, Mamaroneck, Pelham, Pleasantville, Port Chester, Tuckahoe NY | Nothing | No list on the tax, treasurer and notice pages (up to 15 pages a site) |
| Bronxville, Elmsford, Ossining, Pelham Manor, Pound Ridge, Rye Brook NY | Not known | The site did not answer, or gave no list of its pages |
| Butler PA | Upset (2026), judicial, repository and surplus lists | Already read: `pa.butler.upset_sale` and three more |
| Dauphin PA | 2026 upset sale list, printed September 28, 2026: 327 properties, $5,781,464.24 | **Built**: `pa.dauphin.upset_sale`. The county took the link down after the sale but still serves the file; the 2027 list is due in mid-August 2027, at a new address |
| Dauphin PA | Judicial sale list | Taken down after the 2026 sale |
| Dauphin PA | Repository list, November 16, 2026 (7 pages) | Not read: no owner, no tax owed and an empty bid column, for lots no one bought, some since 1983 |
