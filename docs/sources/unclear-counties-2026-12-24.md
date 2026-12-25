# The counties still marked "free source, not built": a yes or no for each

Checked 2026-12-24 (UTC). Scope: every cell the County records coverage page labels "free source,
not built" in TN, SC, FL, MD, PA, NM, CO, KY, LA, GA, WV, CA and WY: 414 cells (deeds, mortgages,
judgments) in 218 counties. The rules are in `access-rulings.md`; vendor verdicts are in
`vendor-platforms.md`. A verdict already on main or on a session branch was reused, not probed
again. The rest got one plain HTTP check each, robots.txt first, and nothing past a bar.

**Result**

| | What |
|---|---|
| Built here (2) | Marlboro SC deeds and mortgages (not loaded); Augusta-Richmond GA civil judgments (loads with the hosted loader after merge) |
| Page label is stale (25 counties) | MD (all 23), Philadelphia PA, Fremont WY: a source is already in the repo |
| Owner's decision (4) | Palm Beach FL, Leon FL, Pasco FL, Broward FL daily file |
| Did not answer: recheck | Darlington SC; Lake, St. Johns (courts) and Taylor FL; Berks, Clearfield, Elk and Westmoreland PA |
| No usable search found | Pueblo CO, Monroe WV, Yolo CA deeds |
| Out | Everything else, with the reason below |

## Built

| Source | Access | State |
|---|---|---|
| `sc.marlboro.recorder_index` (Cott eSearch, `cotthosting.com`) | robots.txt 404, no login, CAPTCHA or terms. Unlike the NC and LA sites of the same vendor, its search page loads no reCAPTCHA. | Built and tested, **not loaded**: it names people, and whether SC sources may do that is still open. Not on the hosted loader's list. |
| `ga.richmond.civil_judgments` (`cocaugustaga.com`, Superior and State Court) | robots.txt 404; the clerk's public "Civil Search" needs no login (the login box is for court officials and attorneys), no CAPTCHA, no terms. | Built and tested, **not loaded**. About 35 hours at 3 seconds a request (estimate), so it is on the hosted loader's list, which reads it after merge. |

Two earlier notes on Augusta, both on unmerged branches, no longer hold. `lane-south` has it Out for a
login behind `www.augustaga.gov/cocaugusta`: that address now redirects to the public search.
`great-fermi` has it "usable, not built", with 4 judgments in 28 decided cases: that counted by
disposition code. Read from docket entries, 6 of the 8 State Court contract cases filed on 2018-06-12
had a judgment. The site shows no amounts and no addresses, so these are leads to price, not
priced judgments.

## Page label is stale

| State | Cells | Source in the repo |
|---|---|---|
| MD | Deeds, 22 counties | `md.sdat.transfers_1` to `_3` |
| MD | Deeds, Baltimore city | `md.baltimore_city.last_sale` |
| PA | Philadelphia deeds and mortgages | `pa.philadelphia.rtt` |
| WY | Fremont judgments | the county's recorder index is configured |

## Owner's decision

| Site | Question |
|---|---|
| Palm Beach FL Official Records (`erec.mypalmbeachclerk.com`, LandmarkWeb, a platform already built) | Opens freely: robots.txt 404, the disclaimer bans nothing, and the page's reCAPTCHA is switched off (empty site key). But the disclaimer links the clerk's "Privacy Policy & Terms of Use", which answers us 403, so nobody has read whether it bans automation. The owner can read it in a browser: `www.mypalmbeachclerk.com/about-us/privacy-policy-terms-of-use`. |
| Pasco FL Official Records (`app.pascoclerk.com`) | Opens freely, but the terms bar reproducing the data and a search needs a name. |
| Leon FL Official Records (`lforms.leonclerk.com/official_records/`) | Opens freely, robots.txt 404, searches by type and date. The page carries switched-off CAPTCHA code: does that count as a bar? |
| Broward FL daily index (SFTP) | The county publishes the user name and password. Published credentials have counted as a login so far. |

## Out, by state

### Tennessee: 65 counties

| Counties | Why |
|---|---|
| Judgments, the 64 counties on `<county>.tncrtinfo.com` | robots.txt disallows everything, and the search has a CAPTCHA (Turnstile). |
| Anderson, deeds, mortgages and judgments (American Land Records) | The site's click-through bans data mining. |

### South Carolina: 43 counties

| Counties | Why |
|---|---|
| Judgments, 41 counties (`www.sccourts.org/case-records-search/`) | robots.txt disallows that path, and the statewide Public Index answers 400 to our agent. |
| Judgments, county-hosted copies | Greenville: robots.txt disallows `/SCJD/`. Lexington: robots.txt names Claude crawlers. Dorchester: 403. Charleston: "You are blocked". Horry, Richland, York, Spartanburg, Berkeley and Florence did not answer at the addresses tried. |
| Deeds, the 12 on SCLandRecords | An account login, and the login page bans robots and data mining. |
| Deeds: Abbeville, Barnwell, Berkeley, Colleton, Florence, Georgetown, Lancaster, Laurens, York (BIS) | robots.txt allows the front page only. |
| Deeds: Allendale, Sumter, Lexington (CountyFusion) | robots.txt disallows everything. |
| Deeds: Beaufort, Greenville (publicsearch.us) | robots.txt bars Claude crawlers. |
| Deeds: Union (Cott RecordRoom) | robots.txt disallows everything. |
| Deeds: Jasper (Courthouse Computer Systems) | reCAPTCHA. |
| Deeds: Clarendon | robots.txt names Claude crawlers. |
| Deeds: Aiken, Spartanburg | Cloudflare 403. |
| Deeds: Dorchester | 403. |
| Deeds: Charleston | "You are blocked from accessing this Web page". |
| Deeds: Darlington | No answer (timeout). Recheck. |

### Florida: 50 counties

| Counties | Why |
|---|---|
| Deeds and mortgages, the 22 on MyFloridaCounty and Baker's own page | MyFloridaCounty: robots.txt disallows everything. Baker: Cloudflare challenge. |
| Judgments, the 26 on CiviTek | Turnstile, and a search needs a name. |
| Judgments: Suwannee (MyFloridaCounty) | robots.txt disallows everything. |
| Deeds: Alachua, Charlotte, Clay, Collier, Escambia, Levy, Monroe, St. Lucie, Union | robots.txt: disallows the search or names Claude crawlers. |
| Deeds: Flagler, Manatee, Pinellas; Broward's index page | Cloudflare challenge. |
| Deeds: Bay, St. Johns, Marion, Polk, Sarasota, Orange | reCAPTCHA. Orange's disclaimer also bans automated access. |
| Deeds: Miami-Dade, Seminole | Turnstile. |
| Deeds: Lee; Leon's second search host | 403. |
| Deeds: Lake, Taylor | robots.txt answers 500 and 502, read as disallow. Recheck. |
| Judgments: Bay, Collier, Monroe, Seminole, Clay | robots.txt. Clay's form also has reCAPTCHA. |
| Judgments: Alachua, Broward, Charlotte, Lake, Orange, St. Lucie, Sarasota | CAPTCHA. |
| Judgments: Flagler, Manatee, Pinellas | Cloudflare challenge. |
| Judgments: Lee | 403. |
| Judgments: Polk | Terms ban programmatic downloads. |
| Judgments: Leon | Opens, but every search needs a name. |
| Judgments: St. Johns | robots.txt timed out. Recheck. |
| Judgments: Taylor | robots.txt answers 502. Recheck. |

### Smaller leftovers

| State | Counties | Why |
|---|---|---|
| PA | Delaware, Indiana, Lawrence deeds (publicsearch.us) | robots.txt bars Claude crawlers. |
| PA | Greene, Lycoming deeds; Luzerne judgments (SearchIQS) | Turnstile, and robots.txt disallows ClaudeBot. |
| PA | Berks, Clearfield, Elk, Westmoreland judgments | Connection reset; robots.txt 500; timeout; 502. Recheck. |
| NM | Doña Ana (publicsearch.us); Colfax, Eddy, Harding, San Juan, Union (CountyFusion) | robots.txt. |
| CO | Arapahoe, Boulder, Routt (publicsearch.us); Denver (CountyFusion) | robots.txt. |
| CO | Pueblo | The county page links no records search. |
| KY | Hardin (Cott eSearch) | reCAPTCHA. |
| KY | Taylor, Webster (American Land Records) | The terms ban data mining. |
| KY | Nelson (Courthouse Computer Systems) | The certificate does not verify, so robots.txt could not be read. The vendor's other sites have reCAPTCHA. |
| LA | Plaquemines, Tangipahoa, West Baton Rouge (Cott eSearch) | reCAPTCHA. |
| GA | Cobb judgments | The terms say large-scale mining will be detected and stopped. |
| WV | Monroe judgments | The index has no date search. |
| WV | Upshur judgments | robots.txt. |
| CA | Placer judgments | An account is needed. |
| CA | San Joaquin judgments | The terms bar automated bulk downloads. |
| CA | Yolo | Court portal 403; the recorder page is 404. |
