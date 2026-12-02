# Legal reads needed (TODO(Brandon))

Sources found during the parcel-owner work (gap-report step 5) whose use depends on a legal
read. Each line says what is blocked and the exact text or statute. Nothing below is loaded
without a restriction tag; the two marked "not loaded" are not in the repo at all.

| Source | Status | What to decide | The text |
|---|---|---|---|
| King County WA Assessor sales file (`EXTR_RPSale.csv`: buyer, seller, price, recording no. on every sale since the 1990s) | **Not loaded** | Whether the project may download it at all. The download page is a disclaimer the requester acknowledges. | "I understand that Washington State law, RCW 42.56.070(9), prohibits the use of lists of individuals for 'commercial purposes' ... may subject me to liability for such commercial use." (info.kingcounty.gov/assessor/DataDownload, read 2026-11-23) |
| Tennessee "Property Boundaries Public Use" (2.14M parcels, owners in 86 counties) | Loaded (`tn.owners.parcels`, read by the `TN` run); the read is still open | Whether a layer that answers without a token may be used although its description restricts it. | "intended for use by state agencies with approved access" (layer description) |
| Montana Cadastral Framework (`mt.statewide.parcels`) | Loaded, tagged `no_mailing_list` | Whether owner names and addresses may be used for outreach. | MCA 2-6-1017: agencies may not distribute or sell a distribution list; "State law does not prevent an individual from compiling a distribution list by examination of records that are otherwise open to public inspection." |
| Washington owner names (`wa.spokane.parcels`; any future WA county) | Loaded, tagged `no_commercial_name_address_lists` | Whether project use is a "commercial purpose" under RCW 42.56.070(9). | RCW 42.56.070(9): agencies may not "give, sell or provide access to lists of individuals requested for commercial purposes." |
| Indiana owner names (`in.marion.parcels`, `config/states/in.yaml`) | Loaded, tagged `no_commercial_name_address_lists` | The same question under Indiana law. | IC 5-14-3-3(f): limits disclosing lists of names and addresses to commercial entities for commercial purposes. |
| Arizona assessor data (`az.maricopa.parcels`, the ADWR county copies, `az.yavapai.parcels`) | Loaded | Whether a commercial-purpose statement is owed. | A.R.S. 39-121.03(D): obtaining public records for a commercial purpose without stating it exposes the requester to treble the fee. |
| Genesee County MI (`mi.genesee.parcels`) | Loaded, tagged `no_redistribution` | Whether showing owner names to users "conveys" the data. | "Requester agrees not to sell, loan or otherwise convey said data to third parties in any digital form." |
| Maricopa County AZ "Unsold Lien Parcels" (1,455 state-held tax liens) | Loaded (`az.maricopa.unsold_tax_liens`, read by the `AZ-MARICOPA` run); the read is still open | Whether to ask the county for the written authorization the license names. | "For Maricopa County government internal use only. For external distribution or use, please contact the Maricopa County Office of Enterprise Technology to obtain written authorization ... Any commercial intent, resale or distribution of this information is prohibited, except in accordance with a sublicensing agreement" (item licenseInfo, read 2026-11-23) |
| Florida Sunbiz corporate data files (officers and managers of every FL entity) | **Not loaded** | Whether an SFTP login with a password the state publishes for everyone counts against the project's no-login rule. | The Data Downloads page offers the files "for informational purposes" on `sftp.floridados.gov`, user `Public`, password printed on the page. |

Not blocked on law, just not found free: San Diego owner names (the official SanGIS layer drops
them; the copy with names is a private firm's 2025 republication), Clark County NV (the City
of Las Vegas `ADDR_OWN` layer is 867,385 blank rows; the Assessor's roll is sold).

## Added 2026-12-01: questions from the state gap report

From `reports/State by state gaps and risks.md` and `research_notes/State by state gaps and risks/legal_operational_risks.md` (to-do item 14). These are questions for counsel, not decisions. Nothing below has been acted on.

| Question | Why it matters | What the notes found |
|---|---|---|
| Texas data-broker law (SB 2121, effective 2025-09-01): does an internal operator that sells nothing fall under it? | Texas is the one state whose definition no longer requires a sale; registration and duties may follow. | The definition turns partly on revenue; the notes could not settle coverage. |
| Buying judgments: is the operator a debt collector, and which licences apply? | Buying consumer judgments in volume and contacting debtors can trigger the FDCPA and Regulation F. | California Debt Collection Licensing Act; New York City DCWP (all debt buyers); Illinois Collection Agency Act (205 ILCS 740); New York assignees file under CPLR 5019(c). No source says whether a bought court judgment is a covered debt under each. |
| New Jersey Daniel's Law: takedown handling and contractor disclosure | Since 2026-08-12 the NJ Supreme Court reads no mental-state requirement into actual-damages claims; constitutionality is pending at the Third Circuit (No. 25-1555). | Takedowns must be honoured within about 10 business days; similar judge and official address laws exist in WI, RI, TX (HB 5081), MD and IL. |
| Washington owner layers already loaded (`wa.*.parcels` without a click-through) | RCW 42.56.070(8) (formerly (9)) and AG Opinion 2019 No. 3 bar commercial use of lists of individuals; this likely reaches the county owner layers, not only King's sales file. | Same question as the King `EXTR_RPSale` row above, wider scope. |
| Arizona commercial-purpose statement and redaction | SB 1372 now asks every requester whether the use is commercial; HB 2327 (2026) widened redaction for protected classes. | Answering truthfully is required; whether internal matching is a "commercial purpose" is the question. |
| Wisconsin DOR delinquent taxpayer list and the child-support lien docket | Both are public by statute but served only as name searches; paging through them by name may count as scraping under the repo's policy. | Free, no login; the docket adds names monthly and liens expire after 5 years. |
| Indiana tax-sale lists held under IC 5-14-3-3(f) | The repo holds Indiana tax-sale layers pending this read. | IC 5-14-3-3(f) limits commercial use of name and address lists obtained from public agencies. |
| South Carolina § 30-2-50 | It makes it a crime to use personal data from public records for commercial solicitation. | Internal matching without solicitation is the likely reading; needs confirmation before any outreach. |
| Hamilton County, Ohio Auditor exports | The auditor "does not endorse use of our data for any commercial purpose". | A disclaimer, not a licence term; whether it binds is the question. |
| Florida Sunbiz shared SFTP login (row above) and Florida DOR files | DOR files remove owners protected under Fla. Stat. § 119.071; Sunbiz is the open login question already listed. | DOR's portal states no use restriction. |
| Hawaii statewide parcels (`hi.statewide.parcels`, geodata.hawaii.gov) | The layer's item links the State of Hawaii web Terms of Use, which bar automated access and commercial use, while its licence text calls the content public domain "to the extent indicated otherwise"; the config's summary says no commercial-use clause was found. Raised 2026-12-02 while adding Maui and Kauai owners. | Whether the state Terms of Use govern this layer; until then the source stays as configured. |
