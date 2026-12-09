# Repo coverage by state: what the equity repo already loads and links (all 50 states + DC)

Scope and method (read this first). Built only from local files in `/home/user/equity` at commit `549d575` (2026-12-01): the adapter registry (`src/equity/adapters/registry.py`, 994 registered source ids, every config under `config/**` is registered: 809 config source ids, 0 unregistered), `src/equity/matching/resolve.py` (`STATES`, `FEDERAL_COURTS`, `FEDERAL_DEBTS`, `NATIONAL_REGISTRIES`), `config/debt_kinds.yaml` (via `resolve.debt_kinds()`), `config/courts.yaml`, `docs/coverage.md`, `docs/gaps.md`, `docs/sources/*.md`, `reports/*.md` and `research_notes/**`. Nothing was fetched from the internet and no repo file was changed. Categories were assigned by a script (source-id keywords + debt kind + doc-type maps in the recorder/lien configs); edge cases are noted inline. "Loaded" below means *registered adapter with a config/fixture*; a dagger (†) marks ids with no finished Parquet (`_counts.json`) in this container's local lake `data/lake/` (489 of 994 built locally, 41 partial, 464 absent), which is machine-local state, not proof the hosted lake lacks them.

Category key used in the matrix: StTax = state tax liens/warrants; FedTax = federal tax liens; Mech = mechanics liens; Code = code/municipal liens and city administrative judgments; HOA = HOA/condo liens; ChSup = child support liens/warrants; Judg = civil money judgments (court, recorded judgment liens, state administrative judgments; incl. small claims/JP); Fcl = foreclosures/lis pendens/sheriff sales; TaxSale = tax sales/delinquent property tax/surplus/land bank; Rec = recorder deeds/mortgages/releases and deed-sales files; Parcel = parcel owner rolls; Biz = Secretary-of-State business registry; UCC; BK = enabled bankruptcy-court RSS; Death = probate/estates/death records; Lic = licence/identifier lists (state boards, taxpayer permits); Permit = permits/code cases/rental and STR registries; Voter; PersonL = unclaimed property and other person lists.

## Which sources are loaded per category in each state, and which categories are empty?

### Takeaway
Every jurisdiction has parcels and 47 have a bankruptcy feed, but debt coverage is thin and lopsided: only 11 states have any civil-judgment source (FL and TX are the only ones with private court money judgments), 9 have state tax liens, 4 have federal tax liens (CT, CO, OR, NY-NYC), 1 has child-support warrants (NY), 1 has HOA-type liens (NYC ACRIS condo common charges), mechanics liens are only latent inside Florida's generic `LN` recorder code, and no state has probate/estate records (only Cook County IL medical-examiner death lists). 16 states have no debt list of a recognised kind at all (AL, AR, HI, ID, MA, ME, MT, ND, NH, NM, NV, OK, RI, TN, WA, WY).

### Cited Findings
- Counts by category (number of registered source ids; "·" = none). Derived from the registry and the classification above — [registry.py](/home/user/equity/src/equity/adapters/registry.py); [resolve.py STATES](/home/user/equity/src/equity/matching/resolve.py); [config/](/home/user/equity/config)

| St | StTax | FedTax | Mech | Code | HOA | ChSup | Judg | Fcl | TaxSale | Rec | Parcel | Biz | UCC | BK | Death | Lic | Permit | Voter | PersonL | Runs |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AK | · | · | · | · | · | · | · | · | 2 | · | 5 | · | · | 1 | · | · | · | · | · | 1 |
| AL | · | · | · | · | · | · | · | · | · | 3 | 16 | · | · | 3 | · | · | · | · | · | 1 |
| AR | · | · | · | · | · | · | · | · | · | · | 2 | · | · | · | · | · | · | · | · | 1 |
| AZ | · | · | · | 1 | · | · | · | · | 8 | · | 15 | · | · | 1 | · | · | 7 | · | · | 4 |
| CA | 3 | · | · | · | · | · | · | 1 | 2 | · | 5 | · | · | 3 | · | 4 | 22 | · | 2 | 1 |
| CO | · | 1 | · | · | · | · | · | · | 3 | 4 | 1 | 1 | 1 | 1 | · | 7 | 5 | 1 | · | 1 |
| CT | 1 | 1 | · | · | · | · | 1 | · | · | 1 | 1 | 1 | 1 | 1 | · | 2 | · | · | · | 1 |
| DC | · | · | · | · | · | · | · | · | 1 | 1 | 1 | 1 | · | 1 | · | · | 2 | · | · | 1 |
| DE | 2 | · | · | · | · | · | · | 2 | · | · | 4 | · | · | 1 | · | 7 | · | · | · | 1 |
| FL | 2 | · | 3 | 5 | · | · | 9 | 3 | 3 | 3 | 1 | · | 1 | 3 | · | 9 | 7 | · | · | 1 |
| GA | · | · | · | · | · | · | 1 | · | 6 | · | 14 | · | · | 3 | · | · | · | · | · | 1 |
| HI | · | · | · | · | · | · | · | · | · | · | 2 | · | · | 1 | · | · | 1 | · | · | **0** |
| IA | · | · | · | · | · | · | · | · | 1 | · | 8 | 1 | · | 2 | · | · | · | · | · | 1 |
| ID | · | · | · | · | · | · | · | · | · | · | 1 | · | · | 1 | · | · | · | · | · | 1 |
| IL | · | · | · | 4 | · | · | 3 | 3 | 3 | 10 | 10 | · | · | 2 | 4 | 8 | 4 | · | 1 | 3 |
| IN | · | · | · | · | · | · | · | · | 3 | 2 | 4 | · | · | 2 | · | · | 2 | · | 1 | 2 |
| KS | · | · | · | · | · | · | · | · | 2 | · | 4 | · | · | 1 | · | · | · | · | · | 1 |
| KY | · | · | · | 1 | · | · | · | 1 | · | · | 4 | · | · | 1 | · | · | 1 | · | · | 1 |
| LA | · | · | · | 1 | · | · | 1 | · | 2 | · | 7 | · | · | 3 | · | 6 | 6 | · | · | 4 |
| MA | · | · | · | · | · | · | · | · | · | · | 1 | · | · | 1 | · | · | 1 | · | 1 | 1 |
| MD | · | · | · | 1 | · | · | 1 | 1 | 4 | 3 | 10 | · | · | · | · | 4 | 1 | · | · | 3 |
| ME | · | · | · | · | · | · | · | · | · | · | 1 | · | · | 1 | · | · | · | · | · | 1 |
| MI | · | · | · | 1 | · | · | 1 | 1 | 11 | 2 | 12 | · | · | 1 | · | · | 5 | · | · | 2 |
| MN | · | · | · | · | · | · | · | 1 | 3 | 7 | 2 | · | · | 1 | · | 1 | 5 | · | 1 | 1 |
| MO | · | · | · | · | · | · | · | · | 2 | · | 5 | · | · | 2 | · | 6 | 4 | · | 2 | 1 |
| MS | · | · | · | · | · | · | · | · | 2 | · | 1 | · | · | 2 | · | · | · | · | · | 1 |
| MT | · | · | · | · | · | · | · | · | · | · | 1 | · | · | 1 | · | · | · | · | · | 1 |
| NC | · | · | · | 1 | · | · | · | · | 3 | · | 1 | · | · | 2 | · | · | 2 | 1 | 1 | 1 |
| ND | · | · | · | · | · | · | · | · | · | · | 1 | · | · | 1 | · | · | · | · | · | 1 |
| NE | 1 | · | · | · | · | · | · | · | 2 | 1 | 6 | · | · | 1 | · | · | · | · | · | 2 |
| NH | · | · | · | · | · | · | · | · | · | · | 2 | · | · | 1 | · | · | · | · | · | 1 |
| NJ | · | · | · | · | · | · | 2 | 16 | · | · | 2 | · | · | 1 | · | · | · | · | 1 | 1 |
| NM | · | · | · | · | · | · | · | · | 1 | · | 5 | · | · | · | · | · | 1 | · | · | 1 |
| NV | · | · | · | · | · | · | · | 2 | 1 | 1 | 3 | · | · | 1 | · | · | 4 | · | · | 2 |
| NY | 1 | 2 | · | 5 | 1 | 1 | 4 | 1 | 6 | 2 | 4 | 2 | 1 | 3 | · | 34 | 12 | · | 2 | 2 |
| OH | · | · | · | 2 | · | · | · | 2 | 16 | 7 | 19 | · | · | 2 | · | · | 13 | · | 3 | 2 |
| OK | · | · | · | · | · | · | · | · | · | 1 | 3 | · | · | 3 | · | · | · | · | 2 | 1 |
| OR | · | 1 | · | · | · | · | · | · | · | 1 | 9 | 1 | 1 | 1 | · | 5 | 1 | · | · | 1 |
| PA | 1 | · | · | 1 | · | · | 2 | 6 | 13 | 2 | 15 | 1 | · | 2 | · | 3 | 7 | · | · | 3 |
| RI | · | · | · | · | · | · | · | · | · | · | 2 | 1 | · | 1 | · | · | · | · | 1 | **0** |
| SC | · | · | · | · | · | · | · | · | 3 | 2 | 13 | · | · | 1 | · | 1 | · | · | · | 1 |
| SD | 1 | · | · | · | · | · | · | · | · | · | 6 | · | · | 1 | · | · | · | · | · | 1 |
| TN | · | · | · | · | · | · | · | · | · | 1 | 7 | · | · | 3 | · | · | 3 | · | · | 1 |
| TX | · | · | · | · | · | · | 7 | · | 6 | 1 | 6 | · | · | 3 | · | 16 | 6 | · | 2 | 5 |
| UT | · | · | · | · | · | · | · | · | 1 | · | 4 | · | · | · | · | · | · | · | · | 1 |
| VA | · | · | · | · | · | · | · | · | 4 | 4 | 22 | · | · | 2 | · | 3 | 7 | · | · | 2 |
| VT | 2 | · | · | · | · | · | · | · | · | 2 | 1 | · | · | 1 | · | 1 | · | · | · | 1 |
| WA | · | · | · | · | · | · | · | · | 2 | 2 | 8 | · | · | 1 | · | 11 | 6 | · | 1 | 1 |
| WI | · | · | · | · | · | · | · | 1 | 1 | 1 | 1 | · | · | 1 | · | · | · | · | 1 | 1 |
| WV | · | · | · | · | · | · | · | · | 2 | · | 2 | · | · | 2 | · | · | · | · | · | 1 |
| WY | · | · | · | · | · | · | · | · | · | · | 1 | · | · | 1 | · | · | · | · | · | 1 |
| States with ≥1 | 9 | 4 | 1 | 11 | 1 | 1 | 11 | 14 | 31 | 24 | 51 | 8 | 5 | 47 | 1 | 18 | 26 | 2 | 15 | 49 |
- `docs/gaps.md` (generated by `equity.gaps`, CI-checked) counts: parcels 51/51 (31 statewide), owner names mapped 50 (30 statewide), recorded deeds/mortgages 6 states, debt lists (any kind) 35, court judgments 2 (FL, TX), bankruptcy feeds 47, business registry 8, match runs 49, zoning 42, ordinance links 1 (NJ) — [docs/gaps.md](/home/user/equity/docs/gaps.md)
- `docs/coverage.md`: 51/51 with a parcel adapter, 43 with owner names *and* values; owner names absent in CA (counties redact), HI, RI (statewide layers lack owners); values absent in DE, KS, ME, NH, NJ; mailing absent in CA, HI, NH, RI — [docs/coverage.md](/home/user/equity/docs/coverage.md)
- Federal tax liens come only from filing-office indexes whose doc-type maps emit `TAX_LIEN_FEDERAL`: `ct.sots.liens` (IRS), `or.sos.ucc` (IRS), `co.sos.ucc` (`lien_irs`), NYC ACRIS ("FEDERAL LIEN-IRS", "NOTICE OF ESTATE TAX LIEN") — [ct.sots.liens.yaml](/home/user/equity/config/liens/ct.sots.liens.yaml); [or.sos.ucc.yaml](/home/user/equity/config/liens/or.sos.ucc.yaml); [co_ucc.py](/home/user/equity/src/equity/adapters/co_ucc.py); [ny.nyc.acris.yaml](/home/user/equity/config/recorders/ny.nyc.acris.yaml)
- Mechanics liens: Hillsborough's `LN` is mapped to `STATUTORY_LIEN` and "also covers construction (mechanic's) liens, which the index does not tell apart"; blocked-alternatives lists "Mechanic's liens as a separate type: not available (FL LN code not separable)" — [fl.hillsborough.or.yaml](/home/user/equity/config/recorders/fl.hillsborough.or.yaml); [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)
- HOA-type liens: ACRIS maps `LOCC` (lien of common charges) to `STATUTORY_LIEN`; no other HOA source exists — [ny.nyc.acris.yaml](/home/user/equity/config/recorders/ny.nyc.acris.yaml)
- Child support: only `ny.dtf.child_support_warrants` (debt kind `tax_warrant`) — [config/liens/ny.dtf.child_support_warrants.yaml](/home/user/equity/config/liens/ny.dtf.child_support_warrants.yaml)
- Death: only `il.cook.me_unclaimed_persons`, `il.cook.me_indigent_cremations`, `il.cook.me_burials`, `il.cook.me_heights_crematory` (`death_records.py`); "Probate indexes: None ... No bulk anywhere checked" — [death_records.py](/home/user/equity/src/equity/adapters/death_records.py); [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)
- Business registries with officers: CT (principals: Officer/Director), NY (Chairman/CEO + DOS process), PA (President/VP/member etc., ~4.2M officer rows), RI (officers/directors/managers), DC (beneficial owners), OR (authorized representatives as "other"); CO and IA publish registered agent only, no officers — [config/business/](/home/user/equity/config/business); [business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md)
- UCC: `co.sos.ucc`, `or.sos.ucc` (monthly, append polls), `ct.sots.liens` (OFS filings), NYC ACRIS personal property, FL OR `FIN` fixture filings — same config files as above.
- Voter files: registered only `nc.sbe.voter_file` (statewide) and `co.boulder.voter_file` (one county); adapters written but not registered (awaiting a delivered/requested file): `oh.sos.voter_file`, `fl.dos.voter_file`, `mi.sos.voter_file`, `co.sos.voter_file`, `wi.wec.voter_file`, `ar.sos.voter_file`, `ms.sos.voter_file`, `ak.doe.voter_file`, `dc.boe.voter_file` — [voter_files.py](/home/user/equity/src/equity/adapters/voter_files.py); [registry.py](/home/user/equity/src/equity/adapters/registry.py)

#### Per-state matrix (non-empty categories with exact source ids, then absent categories, then blocked/waiting)

Header line per state: parcel status and mapped fields from `docs/gaps.md`/`docs/coverage.md`; match-run keys from `resolve.STATES`; debt kinds from `docs/gaps.md`; voter-file legal verdict from `reports/Voter file access by state.md`; recorder records-request score from `reports/Recorder data records laws by state.md`; feeds mapped in `config/courts.yaml` but not enabled. "Configured-but-blocked" text summarises `config/coverage_notes.yaml`, `config/courts.yaml` comments, `docs/sources/gap-states.md`, `docs/sources/blocked-alternatives.md`, `reports/Legal reads needed.md`, `reports/Gaps and deal flow.md`, `docs/sources/business-registry-sources.md` and `reports/More free judgment sources.md`.

#### AK

Parcels: 5 of 30 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: attribution_required, internal_use_only, no_redistribution. Match runs: `AK`. Debts by kind (gaps.md): tax_delinquency (1). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `ak.fairbanks_north_star.tax_foreclosures`, `ak.kenai_peninsula.land_sale`† |
| Parcel owner rolls | `ak.anchorage.parcels`, `ak.fairbanks_north_star.parcels`, `ak.juneau.parcels`, `ak.kenai_peninsula.parcels`, `ak.matanuska_susitna.parcels` |
| Bankruptcy court RSS | `us.akb.rss` |
| Debt-type sources read by no match run | `ak.kenai_peninsula.land_sale`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels: no statewide layer; Mat-Su licence internal-use only; Ketchikan layer has shifted columns (to do) [coverage_notes]. Voter: `ak.doe.voter_file` adapter written, not registered, awaiting a requested file. Business registry: commerce.alaska.gov DataDome CAPTCHA 403. Unclaimed property: needs request/fee.

#### AL

Parcels: 16 of 67 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: no_redistribution. Match runs: `AL`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1. Mapped courts not enabled: alnd.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Recorder deeds, mortgages, releases; sales files | `al.houston.last_deed`, `al.lauderdale.last_deed`, `al.madison.last_deed` |
| Parcel owner rolls | `al.baldwin.parcels`†, `al.blount.parcels`†, `al.cullman.parcels`, `al.dekalb.parcels`, `al.elmore.parcels`†, `al.etowah.parcels`†, `al.houston.parcels`, `al.jefferson.parcels`, `al.lauderdale.parcels`, `al.madison.parcels`, `al.marshall.parcels`, `al.mobile.parcels`, `al.montgomery.parcels`, `al.morgan.parcels`, `al.talladega.parcels`, `al.tuscaloosa.parcels` |
| Bankruptcy court RSS | `us.almb.rss`, `us.alnb.rss`, `us.alsb.rss` |
| District court RSS | `us.almd.rss`†, `us.alsd.rss`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list of any kind [gaps.md]. Bankruptcy: alnd district feed empty. Business registry: no bulk (forms + RA PDF only). Voter: closed to commercial use (Act 2026-570). Recorder index: residency blocker (score 1). Unclaimed: needs request/fee.

#### AR

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: none. Match runs: `AR`. Debts by kind (gaps.md): —. Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 1. Mapped courts not enabled: areb, arwb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `ar.pulaski.parcels`†, `ar.statewide.parcels` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Bankruptcy court RSS; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels: statewide CAMP has no mailing address (Pulaski adds it); Benton server resets connections. Bankruptcy: areb and arwb robots.txt disallow the feed, so no AR bankruptcy feed. Debt: Commissioner of State Lands auction catalog held (vendor map app, no file). Voter: `ar.sos.voter_file` written, awaiting delivered file. Business registry: paid Tyler portal. Recorder: citizens-only blocker (1). Unclaimed: needs request/fee.

#### AZ

Parcels: 15 of 15 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: no_redistribution. Match runs: `AZ-COCHISE`, `AZ-COUNTIES`, `AZ-MARICOPA`, `AZ-PIMA`. Debts by kind (gaps.md): code_enforcement_lien (1); tax_delinquency (4); tax_lien (3). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `az.tucson.code_liens` |
| Tax sale / delinquent property tax / surplus | `az.cochise.tax_deed_auction`, `az.cochise.tax_liens`, `az.coconino.tax_liens`, `az.maricopa.delinquent_tax_parcels`, `az.maricopa.unsold_tax_liens`, `az.mohave.excess_proceeds`†, `az.navajo.back_tax_auction`, `az.yavapai.tax_sale` |
| Parcel owner rolls | `az.apache.parcels`, `az.cochise.parcels`†, `az.coconino.parcels`, `az.gila.parcels`, `az.graham.parcels`, `az.greenlee.parcels`, `az.la_paz.parcels`, `az.maricopa.parcels`, `az.mohave.parcels`, `az.navajo.parcels`, `az.pima.parcels`†, `az.pinal.parcels`, `az.santa_cruz.parcels`, `az.yavapai.parcels`, `az.yuma.parcels` |
| Bankruptcy court RSS | `us.azb.rss` |
| Permits/code cases/rentals | 7: `az.glendale.code_compliance`, `az.mesa.building_permits`, `az.mesa.code_compliance`, `az.peoria.building_permits`, `az.scottsdale.short_term_rentals`, `az.tempe.building_permits`, `az.tucson.code_cases` |
| Debt-type sources read by no match run | `az.maricopa.delinquent_tax_parcels`, `az.mohave.excess_proceeds`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels: ADWR county copies `no_redistribution`; A.R.S. 39-121.03 commercial-purpose statement decided to apply (gap-states.md 2026-11-18) and still flagged in Legal reads; Yavapai licence non-commercial. `az.maricopa.unsold_tax_liens` was 'not loaded' in reports/Legal reads needed.md but is now registered and read by `AZ-MARICOPA`. Business: Corporation Commission has no bulk; AZ ROC behind Cloudflare. Voter: felony bar. Recorder: score 1 (purpose statement + commercial fee). Unclaimed: barred/search-only.

#### CA

Parcels: 5 of 58 counties; owner names no, values yes, mailing no; fields mapped: owner, address, value, homestead, land use, zoning; use tags: none. Match runs: `CA`. Debts by kind (gaps.md): foreclosure (1); tax_delinquency (3); tax_lien (2). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2. Mapped courts not enabled: canb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `ca.cdtfa.top500`, `ca.ftb.top500_corporate`, `ca.ftb.top500_personal` |
| Foreclosure / lis pendens / sheriff sale | `ca.los_angeles.registered_foreclosures`† |
| Tax sale / delinquent property tax / surplus | `ca.los_angeles.defaulted_tax`, `ca.sonoma.defaulted_tax`† |
| Parcel owner rolls | `ca.losangeles.parcels`†, `ca.riverside.parcels`†, `ca.san_jose.parcels`†, `ca.sanbernardino.parcels`†, `ca.sandiego.parcels`† |
| Bankruptcy court RSS | `us.cacb.rss`, `us.caeb.rss`, `us.casb.rss` |
| District court RSS | `us.cacd.rss`†, `us.caed.rss`†, `us.cand.rss`†, `us.casd.rss`† |
| Licences/identifiers | `ca.berkeley.business_licenses`, `ca.corona.business_licenses`, `ca.los_angeles.businesses`†, `ca.san_francisco.businesses`† |
| Permits/code cases/rentals | 22: `ca.los_angeles.building_permits`, `ca.los_angeles.building_permits_2010s`, `ca.los_angeles.building_permits_pre2010`, `ca.los_angeles.code_cases_closed`, `ca.los_angeles.code_cases_open`, `ca.los_angeles.lahd_enforcement_cases`, `ca.los_angeles.lahd_eviction_notices`, `ca.los_angeles.lahd_landlord_declarations`†, `ca.los_angeles.lahd_tenant_buyouts`, `ca.los_angeles.lahd_violations`†, `ca.marin.building_permits`†, `ca.sacramento.building_permits`†, `ca.sacramento.building_permits_archive`†, `ca.sacramento.short_term_rentals`†, `ca.san_diego.code_enforcement`†, `ca.san_diego.short_term_rentals`†, `ca.san_francisco.building_permits`†, `ca.san_francisco.dbi_complaints`†, `ca.san_francisco.dbi_violations`†, `ca.san_jose.building_permits_active`†, `ca.san_jose.building_permits_expired`†, `ca.san_jose.building_permits_under_inspection`† |
| Unclaimed property/other person lists | `ca.orange_county.unclaimed_property`†, `ca.sco.unclaimed_property`† |
| Statewide zoning/ordinance links | `ca.statewide.zoning`† |
| Debt-type sources read by no match run | `ca.sonoma.defaulted_tax`† |

Absent (no source): Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Voter file.

Configured-but-blocked / waiting / held: Parcel owner names redacted by every county checked (coverage_notes 2026-11-25); SanGIS names only in a private republication; county secured rolls sold (LA $50 etc., needs approval). Bankruptcy: canb robots disallow. CSLB licence/personnel files need a hand download (F5 WAF). `ca.sco.unclaimed_property` registered but SCO host behind Cloudflare (blocked-alternatives). Santa Clara civil index needs a fee request. Business: bizfile bulk paid. Voter: purpose-restricted. Recorder: 2.

#### CO

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: attribution_required, no_resale. Match runs: `CO`. Debts by kind (gaps.md): statutory_lien (1); tax_delinquency (1); tax_lien (2). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Federal tax liens | `co.sos.ucc`† |
| Tax sale / delinquent property tax / surplus | `co.douglas.tax_lien_sale`†, `co.lake.tax_lien_sale`, `co.saguache.tax_lien_sale`† |
| Recorder deeds, mortgages, releases; sales files | `co.adams.property_sales`†, `co.denver.property_sales`†, `co.douglas.property_sales`†, `co.weld.property_sales`† |
| Parcel owner rolls | `co.statewide.parcels`† |
| Business registry | `co.sos.business`† |
| UCC | `co.sos.ucc`† |
| Bankruptcy court RSS | `us.cob.rss` |
| Licences/identifiers | 7: `co.cdor.liquor`†, `co.cdor.tobacco`, `co.denver.business_licenses`†, `co.dora.licenses`†, `co.dre.real_estate`†, `co.sos.charities`, `co.sos.notaries` |
| Permits/code cases/rentals | `co.boulder.construction_permits`†, `co.boulder.rental_licenses`†, `co.denver.commercial_permits`†, `co.denver.residential_permits`†, `co.denver.short_term_rentals`† |
| Voter file | `co.boulder.voter_file`† |

Absent (no source): State tax liens/warrants; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Probate/estates/death; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Voter: statewide `co.sos.voter_file` written, awaiting delivered file (only Boulder county file registered). Douglas CO investor/county-held liens (1,395) not linkable (account no. only); Douglas lien layer empties between sales. Business registry has no officers (registered agent only). Recorder: 2 (paid daily bulk). Unclaimed: needs request/fee.

#### CT

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: none. Match runs: `CT`. Debts by kind (gaps.md): recorded_judgment_or_lien (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 4.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `ct.sots.liens` |
| Federal tax liens | `ct.sots.liens` |
| Civil money judgments (court, recorded, admin) | `ct.sots.liens` |
| Recorder deeds, mortgages, releases; sales files | `ct.cama.sales`† |
| Parcel owner rolls | `ct.statewide.parcels`† |
| Business registry | `ct.sos.business`† |
| UCC | `ct.sots.liens` |
| Bankruptcy court RSS | `us.ctb.rss` |
| Licences/identifiers | `ct.dcp.licenses`†, `ct.dmv.dealers`† |

Absent (no source): Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Probate/estates/death; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Civil court bulk needs request (fee/licence). CT real estate sales 5mzw-sjtu not built (no names; `ct.cama.sales` used instead). CT DEEP enforcement orders not built. Voter: closed 2026. Recorder: 4 (169 town clerks; pilot list). Unclaimed: needs request.

#### DC

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, value, homestead, land use; use tags: none. Match runs: `DC`. Debts by kind (gaps.md): tax_delinquency (1). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `dc.otr.delinquent_taxes` |
| Recorder deeds, mortgages, releases; sales files | `dc.otr.property_sales`† |
| Parcel owner rolls | `dc.statewide.parcels` |
| Business registry | `dc.dlcp.business` |
| Bankruptcy court RSS | `us.dcb.rss` |
| Permits/code cases/rentals | `dc.dob.building_permits`†, `dc.otr.vacant_blighted`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; UCC; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Voter: `dc.boe.voter_file` written, awaiting delivered file. Recorder: 3 (single Recorder of Deeds). 'DC Tax Liens' discovery lead turned out to be Douglas County NE. Unclaimed: needs request.

#### DE

Parcels: statewide; owner names yes, values no, mailing yes; fields mapped: owner, address, land use; use tags: none. Match runs: `DE`. Debts by kind (gaps.md): tax_delinquency (2). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `de.revenue.top_delinquent_business`, `de.revenue.top_delinquent_personal` |
| Foreclosure / lis pendens / sheriff sale | `de.new_castle.sheriff_sales`†, `de.sussex.sheriff_sales`† |
| Parcel owner rolls | `de.kent.parcels`, `de.newcastle.parcels`, `de.statewide.parcels`†, `de.sussex.parcels` |
| Bankruptcy court RSS | `us.deb.rss` |
| Licences/identifiers | 7: `de.dnrec.wastewater_licensees`, `de.dpr.licenses`†, `de.dps.bail_enforcement_agents`, `de.dps.private_investigators`, `de.revenue.business_licenses`†, `de.revenue.historical_business_licenses`, `de.sos.notaries` |
| Debt-type sources read by no match run | `de.new_castle.sheriff_sales`†, `de.sussex.sheriff_sales`† |

Absent (no source): Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels carry no values. Business: Division of Corporations has no bulk and prohibits data mining. Voter: non-commercial statement. Recorder: citizens-only blocker (1). Unclaimed: barred.

#### FL

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use; use tags: none. Match runs: `FL`. Debts by kind (gaps.md): administrative_judgment (1); code_enforcement_lien (4); court_judgment (3); recorded_judgment_or_lien (3); tax_lien (1); tax_warrant (1). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 5. Mapped courts not enabled: flnd.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `fl.dor.tax_warrants`, `fl.hillsborough.or` |
| Mechanics liens (only inside FL `LN` code, not separable) | `fl.hernando.or`, `fl.hillsborough.or`, `fl.putnam.or` |
| Code/municipal liens, admin judgments | `fl.lee.nuisance_liens`, `fl.miami_dade.building_liens`, `fl.miami_dade.code_collections`, `fl.miami_dade.code_liens`, `fl.miami_dade.waste_judgments` |
| Civil money judgments (court, recorded, admin) | `fl.citrus.civil`, `fl.hernando.civil.filings`, `fl.hernando.or`, `fl.hillsborough.civil.cases`, `fl.hillsborough.civil.filings`, `fl.hillsborough.garnishment`, `fl.hillsborough.or`, `fl.miami_dade.waste_judgments`, `fl.putnam.or` |
| Foreclosure / lis pendens / sheriff sale | `fl.hernando.or`, `fl.hillsborough.or`, `fl.putnam.or` |
| Tax sale / delinquent property tax / surplus | `fl.broward.tax_certificates`, `fl.lee.surplus_lands`†, `fl.orange.tax_deed_sales`† |
| Recorder deeds, mortgages, releases; sales files | `fl.hernando.or`, `fl.hillsborough.or`, `fl.putnam.or` |
| Parcel owner rolls | `fl.statewide.parcels`† |
| UCC | `fl.hillsborough.or` |
| Bankruptcy court RSS | `us.flmb.rss`, `us.flnb.rss`, `us.flsb.rss` |
| District court RSS | `us.flmd.rss`†, `us.flsd.rss`† |
| Licences/identifiers | 9: `fl.dbpr.alcohol_tobacco`, `fl.dbpr.licenses`, `fl.dbpr.real_estate`, `fl.dbpr.yacht_brokers`, `fl.fwc.commercial_licenses`, `fl.fwc.recreational_licenses`†, `fl.gainesville.business_tax_receipts`, `fl.orlando.business_tax_receipts`, `fl.orlando.short_term_rentals`† |
| Permits/code cases/rentals | 7: `fl.cape_coral.building_permits`†, `fl.miami_dade.building_permits`†, `fl.miami_dade.building_violations`†, `fl.miami_dade.code_violations`†, `fl.orlando.code_enforcement_cases`†, `fl.orlando.permit_applications`†, `fl.orlando.short_term_rentals`† |
| Debt-type sources read by no match run | `fl.hernando.civil.filings`, `fl.hillsborough.civil.filings`, `fl.lee.surplus_lands`†, `fl.orange.tax_deed_sales`† |

Absent (no source): Federal tax liens; HOA/condo liens; Child support; Business registry; Probate/estates/death; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Sunbiz officers + federal tax lien filings behind a published shared SFTP login: legal read pending (reports/Legal reads needed.md). Clerks: Broward OR FTP / Pasco subscription need subscription; Miami-Dade, Palm Beach, Lee, Lake sell index feeds; Pinellas/Orange/Duval need Chapter 119 requests. Hillsborough 'Money in Escrow' surplus PDF and tax-deed claim workbook not built. Mechanic's liens not separable from FL `LN`. RealAuction (all FL tax deed/lien auctions) 403. flnd district feed empty. Voter: `fl.dos.voter_file` written, awaiting file (FWC licence holders loaded as substitute). Recorder: 5.

#### GA

Parcels: 14 of 159 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: no_redistribution, no_resale. Match runs: `GA`. Debts by kind (gaps.md): tax_delinquency (4). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 4. Mapped courts not enabled: gand, gasd.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Civil money judgments (court, recorded, admin) | `ga.fulton.superior_pending_civil`† |
| Tax sale / delinquent property tax / surplus | `ga.albany.delinquent_taxes`, `ga.dekalb.delinquent_taxes`†, `ga.dekalb.excess_funds`†, `ga.dekalb.surplus_property`†, `ga.gwinnett.delinquent_taxes`†, `ga.richmond.delinquent_taxes`† |
| Parcel owner rolls | `ga.bartow.parcels`†, `ga.bibb.parcels`†, `ga.chatham.parcels`, `ga.cherokee.parcels`†, `ga.clarke.parcels`†, `ga.clayton.parcels`, `ga.cobb.parcels`, `ga.dekalb.parcels`, `ga.dougherty.parcels`, `ga.forsyth.parcels`†, `ga.fulton.parcels`, `ga.gwinnett.parcels`, `ga.lowndes.parcels`†, `ga.richmond.parcels`† |
| Bankruptcy court RSS | `us.gamb.rss`, `us.ganb.rss`, `us.gasb.rss` |
| District court RSS | `us.gamd.rss`† |
| Debt-type sources read by no match run | `ga.dekalb.excess_funds`†, `ga.dekalb.surplus_property`†, `ga.fulton.superior_pending_civil`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: GSCCCA statewide lien index paid. Business registry bulk $1,000 + monthly (signed agreement). Gwinnett excess-funds PDF not built; Fulton 'Tax Deed Activity' is a work queue, not a debt list. gand/gasd district feeds empty. Voter: commercial ban. Recorder: 4. Unclaimed: needs request.

#### HI

Parcels: statewide; owner names no, values no, mailing no; fields mapped: zoning; use tags: none. Match runs: **none**. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `hi.honolulu.owners`†, `hi.statewide.parcels`† |
| Bankruptcy court RSS | `us.hib.rss` |
| Permits/code cases/rentals | `hi.honolulu.building_permits`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No match run in resolve.STATES. Statewide parcel layer maps only zoning (no owner, value, mailing); `hi.honolulu.owners` registered (Honolulu owners) but not in any run. No debt list. Business: data.honolulu.gov registry stale (~2016), deliberately not loaded. Voter: restricted. Recorder: 3 (single statewide BOC; on the records-request pilot list). Unclaimed: needs request.

#### IA

Parcels: 8 of 99 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use, zoning; use tags: no_resale. Match runs: `IA`. Debts by kind (gaps.md): tax_lien (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 4.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `ia.linn.tax_sale_certificates`† |
| Parcel owner rolls | `ia.blackhawk.parcels`, `ia.dubuque.parcels`†, `ia.johnson.parcels`, `ia.linn.parcels`, `ia.pottawattamie.parcels`†, `ia.scott.parcels`, `ia.story.parcels`, `ia.woodbury.parcels` |
| Business registry | `ia.sos.business` |
| Bankruptcy court RSS | `us.ianb.rss`, `us.iasb.rss` |
| Debt-type sources read by no match run | `ia.linn.tax_sale_certificates`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels: 8 of 99 counties; Polk (largest) HTML forms only. Iowa DNR UST lien PDF (3 liens) not built. Business loaded but no officers (RA only). Voter: commercial ban. Recorder: 4 (ICRA on pilot list). Unclaimed: barred.

#### ID

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead; use tags: no_mailing_list. Match runs: `ID`. Debts by kind (gaps.md): —. Voter-file law (reports): allowed with conditions. Recorder-request score (reports, 1-5): 4.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `id.statewide.parcels` |
| Bankruptcy court RSS | `us.idb.rss` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list. Business/UCC: paid ($30 + per file; UCC $125/file). Parcels tagged `no_mailing_list`. Voter: conditional (no solicitation). Recorder: 4 (Ada on pilot list). Unclaimed: barred.

#### IL

Parcels: 10 of 102 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: internal_use_only, no_redistribution. Match runs: `IL-COLLAR`, `IL-COOK`, `IL-COUNTIES`. Debts by kind (gaps.md): administrative_judgment (3); foreclosure (2); housing_court_case (1); tax_lien (2). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2. Mapped courts not enabled: ilnb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `il.chicago.building_scofflaws`†, `il.chicago.doah_judgments`, `il.chicago.doe_judgments`, `il.chicago.vacant_building_judgments` |
| Civil money judgments (court, recorded, admin) | `il.chicago.doah_judgments`, `il.chicago.doe_judgments`, `il.chicago.vacant_building_judgments` |
| Foreclosure / lis pendens / sheriff sale | `il.chicago.foreclosed_rental_owners`†, `il.cook.recorder_foreclosures_2011`†, `il.cook.recorder_foreclosures_2012`† |
| Tax sale / delinquent property tax / surplus | `il.chicago.city_owned_land`†, `il.cook.annual_tax_sale`†, `il.cook.scavenger_sale`† |
| Recorder deeds, mortgages, releases; sales files | `il.cook.recorder_foreclosures_2011`†, `il.cook.recorder_foreclosures_2012`†, `il.cook.recorder_mortgages_2011`†, `il.cook.recorder_mortgages_2012`†, `il.cook.recorder_mortgages_2013_2015`†, `il.cook.recorder_quitclaims_2011`†, `il.cook.recorder_quitclaims_2012`†, `il.cook.recorder_quitclaims_2013_2015`†, `il.cook.sales`, `il.ptax.transfers` |
| Parcel owner rolls | `il.adams.parcels`, `il.cook.parcels`, `il.dupage.parcels`, `il.kane.parcels`, `il.lake.parcels`, `il.madison.parcels`, `il.mchenry.parcels`, `il.peoria.parcels`, `il.whiteside.parcels`, `il.winnebago.parcels`† |
| Bankruptcy court RSS | `us.ilcb.rss`†, `us.ilsb.rss`† |
| Probate/estates/death | `il.cook.me_burials`†, `il.cook.me_heights_crematory`†, `il.cook.me_indigent_cremations`†, `il.cook.me_unclaimed_persons`† |
| Licences/identifiers | 8: `il.chicago.business_licenses`†, `il.chicago.shared_housing`†, `il.cook.registered_businesses`, `il.idfpr.licenses`†, `il.idph.asbestos_contractors`, `il.idph.asbestos_professionals`, `il.idph.asbestos_workers`, `il.idph.lead_inspectors` |
| Permits/code cases/rentals | `il.chicago.building_permits`†, `il.chicago.foreclosed_rental_owners`†, `il.chicago.shared_housing`†, `il.cook.assessor_permits`† |
| Unclaimed property/other person lists | `il.chicago.foreclosed_rental_owners`† |
| Debt-type sources read by no match run | `il.chicago.building_scofflaws`†, `il.chicago.city_owned_land`†, `il.chicago.foreclosed_rental_owners`†, `il.cook.annual_tax_sale`†, `il.cook.recorder_foreclosures_2011`†, `il.cook.recorder_foreclosures_2012`†, `il.cook.scavenger_sale`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Business registry; UCC; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Bankruptcy: ilnb (Chicago) robots disallow; only ilcb/ilsb enabled. IL PTAX Cook forms vbnw-q5s8 not built (no names). IL unclaimed: no bulk, finders licensed. Business registry blocked. Voter: felony bar. Recorder: 2. Many Cook recorder/scavenger/tax-sale lists are loaded but in no run.

#### IN

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: attribution_required, no_commercial_name_address_lists, no_resale. Match runs: `IN`, `IN-STJOSEPH`. Debts by kind (gaps.md): tax_delinquency (3). Voter-file law (reports): allowed with conditions. Recorder-request score (reports, 1-5): 1.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `in.delaware.tax_sale`, `in.delaware.tax_sale_results`, `in.st_joseph.tax_sale` |
| Recorder deeds, mortgages, releases; sales files | `in.dlgf.sales_disclosures`†, `in.st_joseph.transfer_history`† |
| Parcel owner rolls | `in.lake.parcels`, `in.marion.parcels`, `in.statewide.parcels`, `in.vanderburgh.parcels` |
| Bankruptcy court RSS | `us.innb.rss`, `us.insb.rss` |
| District court RSS | `us.innd.rss`†, `us.insd.rss`† |
| Permits/code cases/rentals | `in.bloomington.rental_permits`†, `in.indianapolis.code_enforcement`† |
| Unclaimed property/other person lists | `in.bloomington.rental_permits`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Owner names limited by IC 5-14-3-3(f) (tagged); Muncie and Hammond tax-sale lists held for that decision; IN IOCS court bulk needs licence. Business blocked. Voter: county copies only, conditional. Recorder: 1 (bulk by contract; 2026 automated-request surcharge). DLGF parcel file 'likely free; ask'.

#### KS

Parcels: 4 of 105 counties; owner names yes, values no, mailing yes; fields mapped: owner, address, land use; use tags: internal_use_only, no_mailing_list, no_redistribution, no_resale. Match runs: `KS`. Debts by kind (gaps.md): tax_delinquency (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `ks.linn.tax_sale`†, `ks.wyandotte.tax_sale`† |
| Parcel owner rolls | `ks.butler.parcels`†, `ks.douglas.parcels`, `ks.shawnee.parcels`†, `ks.wyandotte.parcels`† |
| Bankruptcy court RSS | `us.ksb.rss` |
| Debt-type sources read by no match run | `ks.linn.tax_sale`†, `ks.wyandotte.tax_sale`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels 4 of 105; Johnson needs KORA form/subscription; Sedgwick firewall + no owners; Shawnee no service; K.S.A. 45-230 bars selling name lists. Wyandotte 'Tax_Delinquent' server 403 (tax-sale list loaded instead). Voter: commercial ban. Recorder: 3.

#### KY

Parcels: 4 of 120 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: none. Match runs: `KY`. Debts by kind (gaps.md): code_enforcement_charge (1); foreclosure (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1. Mapped courts not enabled: kyeb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `ky.louisville.code_final_orders`† |
| Foreclosure / lis pendens / sheriff sale | `ky.louisville.metro_foreclosures`† |
| Parcel owner rolls | `ky.boone.parcels`, `ky.campbell.parcels`†, `ky.kenton.parcels`†, `ky.pendleton.parcels`† |
| Bankruptcy court RSS | `us.kywb.rss` |
| Permits/code cases/rentals | `ky.louisville.short_term_rentals`† |
| Debt-type sources read by no match run | `ky.louisville.code_final_orders`†, `ky.louisville.metro_foreclosures`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Civil money judgments; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Statewide parcels held for state agencies; LOJIC/Lexington free layers lack owners. Bankruptcy: kyeb robots disallow (only kywb). Business blocked. Voter: commercial ban. Recorder: residents-only blocker (1). Louisville code final orders and metro foreclosures loaded but in no run. Unclaimed: needs request.

#### LA

Parcels: 7 of 64 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use; use tags: internal_use_only. Match runs: `LA-COUNTIES`, `LA-EBR`, `LA-LAFAYETTE`, `LA-NOLA`. Debts by kind (gaps.md): administrative_judgment (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `la.nola.code_hearing_judgments` |
| Civil money judgments (court, recorded, admin) | `la.nola.code_hearing_judgments` |
| Tax sale / delinquent property tax / surplus | `la.ebr.adjudicated_parcels`†, `la.shreveport.adjudicated_property`† |
| Parcel owner rolls | `la.ascension.parcels`†, `la.eastbatonrouge.parcels`, `la.lafayette.parcels`†, `la.livingston.parcels`†, `la.orleans.parcels`, `la.st_bernard.parcels`†, `la.tangipahoa.parcels`† |
| Bankruptcy court RSS | `us.laeb.rss`, `us.lamb.rss`, `us.lawb.rss` |
| District court RSS | `us.laed.rss`†, `us.lamd.rss`†, `us.lawd.rss`† |
| Licences/identifiers | `la.ebr.abc_licenses`, `la.ebr.registered_businesses`, `la.nola.business_licenses`†, `la.nola.noncommercial_str_licenses`†, `la.nola.short_term_rentals`, `la.nola.str_permit_applications`† |
| Permits/code cases/rentals | `la.ebr.building_permits`, `la.nola.code_enforcement_cases`†, `la.nola.noncommercial_str_licenses`†, `la.nola.permits`†, `la.nola.short_term_rentals`, `la.nola.str_permit_applications`† |
| Debt-type sources read by no match run | `la.ebr.adjudicated_parcels`†, `la.shreveport.adjudicated_property`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels 7 of 64 parishes; Jefferson no owners; St. Tammany resets; Caddo/Calcasieu none. NOLA sheriff-sale lien foreclosure file stale since 2018. Business blocked. Voter: non-commercial. Recorder: 2. EBR/Shreveport adjudicated lists in no run.

#### MA

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: none. Match runs: `MA`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `ma.statewide.parcels` |
| Bankruptcy court RSS | `us.mab.rss` |
| Permits/code cases/rentals | `ma.cambridge.short_term_rentals`† |
| Unclaimed property/other person lists | `ma.framingham.unclaimed_checks`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list: DOR tax-delinquent disclosure (>$25k) is a POST search form with anti-forgery token, held. Business blocked. Voter: not a public record. Recorder: 3 (21 state-run registries). Unclaimed: needs request.

#### MD

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: attribution_required. Match runs: `MD-BALTIMORE`, `MD-COUNTIES`, `MD-PRINCE-GEORGES`. Debts by kind (gaps.md): administrative_order (1); code_enforcement_lien (1); foreclosure (1); tax_lien (4). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 4. Mapped courts not enabled: mdb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `md.baltimore_city.citation_liens`† |
| Civil money judgments (court, recorded, admin) | `md.mhic.guaranty_fund_awards` |
| Foreclosure / lis pendens / sheriff sale | `md.prince_georges.foreclosures`† |
| Tax sale / delinquent property tax / surplus | `md.baltimore_city.in_rem_candidates`†, `md.baltimore_city.tax_lien_certificate_sale`†, `md.baltimore_city.tax_sale_2026`†, `md.st_marys.tax_sale`† |
| Recorder deeds, mortgages, releases; sales files | `md.sdat.transfers_1`, `md.sdat.transfers_2`, `md.sdat.transfers_3` |
| Parcel owner rolls | `md.anne_arundel.parcels`, `md.baltimore_city.parcels`†, `md.baltimore_county.parcels`, `md.charles.parcels`, `md.montgomery.parcels`†, `md.prince_georges.parcels`, `md.st_marys.parcels`, `md.statewide.parcels`†, `md.washington.parcels`, `md.wicomico.parcels` |
| Licences/identifiers | `md.montgomery.alcohol_licenses`, `md.montgomery.electrical_businesses`, `md.montgomery.fire_system_licenses`, `md.montgomery.master_electricians` |
| Permits/code cases/rentals | `md.baltimore_city.vacant_building_notices`† |
| Statewide zoning/ordinance links | `md.statewide.zoning`† |
| Debt-type sources read by no match run | `md.mhic.guaranty_fund_awards` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Business registry; UCC; Bankruptcy court RSS; Probate/estates/death; Voter file; Unclaimed property/other person lists.

Configured-but-blocked / waiting / held: geodata.md.gov statewide host in emergency maintenance (mirror to do). Bankruptcy: mdb robots disallow, so no MD bankruptcy feed. District Court judgments sold ($2,775); District Court eviction data has no party names. Baltimore 2025 tax sale (15,686) held (no redemption shown). SDAT CAMA sold via SpecPrint. Business blocked. Voter: MD voters only. Recorder: 4.

#### ME

Parcels: statewide; owner names yes, values no, mailing yes; fields mapped: owner, land use; use tags: none. Match runs: `ME`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `me.statewide.parcels` |
| Bankruptcy court RSS | `us.meb.rss`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list. Parcels carry no values or mailing in some fields. Business blocked. Voter: closed to commerce. Recorder: blocker (bulk only by voluntary registry agreement, 2026).

#### MI

Parcels: 12 of 83 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use, zoning; use tags: no_redistribution. Match runs: `MI-COUNTIES`, `MI-DETROIT`. Debts by kind (gaps.md): administrative_judgment (1); foreclosure (1); tax_delinquency (9). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 2. Mapped courts not enabled: miwb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `mi.detroit.blight_judgments` |
| Civil money judgments (court, recorded, admin) | `mi.detroit.blight_judgments` |
| Foreclosure / lis pendens / sheriff sale | `mi.kalamazoo.foreclosed_2022`† |
| Tax sale / delinquent property tax / surplus | `mi.detroit.dlba_auction_sales`†, `mi.eaton.tax_foreclosure_sale`, `mi.genesee.land_bank`†, `mi.kalamazoo.delinquent_2024`†, `mi.kalamazoo.delinquent_taxes`, `mi.kalamazoo.forfeited_2018`†, `mi.kalamazoo.forfeited_2020`†, `mi.kalamazoo.forfeited_2023`†, `mi.kalamazoo.forfeited_2024`†, `mi.kalamazoo.forfeited_parcels`, `mi.lenawee.tax_sale` |
| Recorder deeds, mortgages, releases; sales files | `mi.detroit.dlba_auction_sales`†, `mi.detroit.property_sales`† |
| Parcel owner rolls | `mi.allegan.parcels`†, `mi.barry.parcels`, `mi.eaton.parcels`, `mi.genesee.parcels`, `mi.grand_traverse.parcels`†, `mi.ingham.parcels`, `mi.kalamazoo.parcels`, `mi.lenawee.parcels`, `mi.macomb.parcels`, `mi.oakland.parcels`†, `mi.ottawa.parcels`, `mi.wayne.parcels`† |
| Bankruptcy court RSS | `us.mieb.rss` |
| District court RSS | `us.mied.rss`†, `us.miwd.rss`† |
| Permits/code cases/rentals | `mi.detroit.building_permits`†, `mi.detroit.demolition_permits`†, `mi.detroit.rental_registrations`†, `mi.detroit.trades_permits`†, `mi.detroit.vacant_property_registrations`† |
| Debt-type sources read by no match run | `mi.detroit.dlba_auction_sales`†, `mi.genesee.land_bank`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: MI EGLE perfected environmental liens: Akamai 403. miwb bankruptcy feed empty. Voter: `mi.sos.voter_file` written, awaiting delivered file. Genesee owner layer `no_redistribution` (legal read). Business blocked. Recorder: 2. Detroit DLBA auction sales and Genesee land bank in no run.

#### MN

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use; use tags: none. Match runs: `MN`. Debts by kind (gaps.md): foreclosure (1); tax_delinquency (3). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Foreclosure / lis pendens / sheriff sale | `mn.dakota.sheriff_sales`† |
| Tax sale / delinquent property tax / surplus | `mn.carlton.tax_forfeited_land_sale`†, `mn.mille_lacs.tax_forfeited_land`†, `mn.wright.tax_forfeited_land`† |
| Recorder deeds, mortgages, releases; sales files | `mn.grant.parcel_sales`†, `mn.isanti.parcel_sales`†, `mn.minneapolis.property_sales`†, `mn.minneapolis.property_sales_2002_2016`†, `mn.minneapolis.property_sales_2014_2015`†, `mn.minneapolis.property_sales_2017`†, `mn.polk.parcel_sales`† |
| Parcel owner rolls | `mn.metro.parcels`†, `mn.statewide.parcels` |
| Bankruptcy court RSS | `us.mnb.rss` |
| Licences/identifiers | `mn.dli.licenses` |
| Permits/code cases/rentals | `mn.minneapolis.building_permits`†, `mn.minneapolis.code_violations`†, `mn.minneapolis.rental_licenses`†, `mn.st_paul.building_permits`†, `mn.st_paul.vacant_buildings`† |
| Unclaimed property/other person lists | `mn.minneapolis.rental_licenses`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Business registry; UCC; Probate/estates/death; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Court bulk (MN) needs request/licence. Ramsey County unclaimed lists exist but robots disallow /resource/. Business blocked. Voter: MN voters only. Recorder: 2 (commercial-value add-on).

#### MO

Parcels: 5 of 115 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: none. Match runs: `MO`. Debts by kind (gaps.md): tax_delinquency (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `mo.kansas_city.land_bank`†, `mo.st_louis_county.post_third_sale` |
| Parcel owner rolls | `mo.greene.parcels`†, `mo.jackson.parcels`, `mo.jefferson.parcels`, `mo.st_charles.parcels`, `mo.st_louis_county.parcels` |
| Bankruptcy court RSS | `us.moeb.rss`, `us.mowb.rss` |
| Licences/identifiers | `mo.atc.liquor`†, `mo.atc.solicitors`, `mo.atc.wholesalers`, `mo.dor.motor_fuel`, `mo.dor.tobacco`, `mo.kcmo.business_licenses`† |
| Permits/code cases/rentals | `mo.kansas_city.permits`†, `mo.kansas_city.permits_2000_2009`†, `mo.kansas_city.permits_2010_2019`†, `mo.kansas_city.permits_2020`† |
| Unclaimed property/other person lists | `mo.kansas_city.llc_affidavits`†, `mo.treasurer.unclaimed_owners`† |
| Debt-type sources read by no match run | `mo.kansas_city.land_bank`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels 5 of 115; St. Louis City robots.txt answers 500 (treated as disallow); Boone/Clay no owner layer; St. Charles bot challenge. Bankruptcy: mob host does not answer (only moeb, mowb). Voter: commercial ban (monetary gain). Business blocked. Recorder: 3.

#### MS

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, zoning; use tags: none. Match runs: `MS-HARRISON`. Debts by kind (gaps.md): tax_delinquency (2). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `ms.harrison.tax_sale_2026`†, `ms.harrison.tax_sale_parcels` |
| Parcel owner rolls | `ms.statewide.parcels` |
| Bankruptcy court RSS | `us.msnb.rss`, `us.mssb.rss` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Statewide tax-lien registry is search-only (records request for extract). Voter: `ms.sos.voter_file` written, awaiting file. Business blocked. Only the `MS-HARRISON` run. Recorder: 3.

#### MT

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: no_mailing_list. Match runs: `MT`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `mt.statewide.parcels` |
| Bankruptcy court RSS | `us.mtb.rss` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list. Statewide cadastral read from ArcGIS Online copy (state host robots disallow /arcgis/*), tagged `no_mailing_list` (MCA 2-6-1017 legal read). Business blocked. Voter: non-commercial only. Recorder: 2.

#### NC

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: none. Match runs: `NC`. Debts by kind (gaps.md): code_enforcement_lien (1); tax_delinquency (3). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 4. Mapped courts not enabled: nceb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `nc.charlotte.municipal_liens`† |
| Tax sale / delinquent property tax / surplus | `nc.buncombe.unpaid_bills`†, `nc.guilford.tax_delinquent`†, `nc.pitt.delinquent_taxes`† |
| Parcel owner rolls | `nc.statewide.parcels` |
| Bankruptcy court RSS | `us.ncmb.rss`, `us.ncwb.rss` |
| District court RSS | `us.nced.rss`†, `us.ncmd.rss`†, `us.ncwd.rss`† |
| Permits/code cases/rentals | `nc.mecklenburg.building_permits`†, `nc.raleigh.building_permits`† |
| Voter file | `nc.sbe.voter_file`† |
| Unclaimed property/other person lists | `nc.raleigh.uncashed_checks`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Wake County real-estate data file 403. nceb bankruptcy feed empty (ncmb/ncwb enabled). NC AOC unclaimed PDFs 403; NC contractors robots; NC real estate 403. Business blocked. Recorder: 4 (Wake on pilot list).

#### ND

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value; use tags: none. Match runs: `ND`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `nd.statewide.parcels` |
| Bankruptcy court RSS | `us.ndb.rss` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list. Business blocked. Voter: no registration; lists to candidates only. Recorder: 2.

#### NE

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: internal_use_only, no_redistribution. Match runs: `NE-COUNTIES`, `NE-DOUGLAS`. Debts by kind (gaps.md): tax_delinquency (1); tax_lien (2). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `ne.dor.delinquent_taxpayers` |
| Tax sale / delinquent property tax / surplus | `ne.dor.delinquent_real_property`, `ne.douglas.tax_liens`† |
| Recorder deeds, mortgages, releases; sales files | `ne.lancaster.property_sales_2013_2018`† |
| Parcel owner rolls | `ne.cass.parcels`, `ne.douglas.parcels`, `ne.hall.parcels`, `ne.lancaster.parcels`, `ne.sarpy.parcels`, `ne.statewide.parcels`† |
| Bankruptcy court RSS | `us.neb.rss` |

Absent (no source): Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Business blocked. Voter: commercial ban. Recorder: 3.

#### NH

Parcels: statewide; owner names yes, values no, mailing no; fields mapped: owner, address, land use; use tags: none. Match runs: `NH`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `nh.nrpc.parcels`, `nh.statewide.parcels`† |
| Bankruptcy court RSS | `us.nhb.rss` |
| Statewide zoning/ordinance links | `nh.statewide.zoning`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists.

Configured-but-blocked / waiting / held: No debt list. Parcels have no values or mailing. Business blocked. Voter: town clerks; commercial definition. Recorder: 2 (citizen-only ambiguity).

#### NJ

Parcels: statewide; owner names yes, values no, mailing yes; fields mapped: owner, address, land use, zoning; use tags: no_redistribution. Match runs: `NJ-MONMOUTH`. Debts by kind (gaps.md): administrative_judgment (2). Voter-file law (reports): allowed with conditions. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Civil money judgments (court, recorded, admin) | `nj.dol.wage_watchlist`, `nj.dol.wall` |
| Foreclosure / lis pendens / sheriff sale | `nj.atlantic.sheriff_sales`†, `nj.bergen.sheriff_sales`†, `nj.burlington.sheriff_sales`†, `nj.camden.sheriff_sales`†, `nj.cape_may.sheriff_sales`†, `nj.cumberland.sheriff_sales`†, `nj.essex.sheriff_sales`†, `nj.gloucester.sheriff_sales`†, `nj.hudson.sheriff_sales`†, `nj.hunterdon.sheriff_sales`†, `nj.middlesex.sheriff_sales`†, `nj.monmouth.sheriff_sales`†, `nj.morris.sheriff_sales`†, `nj.passaic.sheriff_sales`†, `nj.salem.sheriff_sales`†, `nj.union.sheriff_sales`† |
| Parcel owner rolls | `nj.monmouth.parcels`, `nj.statewide.parcels`† |
| Bankruptcy court RSS | `us.njb.rss` |
| District court RSS | `us.njd.rss`† |
| Unclaimed property/other person lists | `nj.treasury.unclaimed_owners`† |
| Statewide zoning/ordinance links | `nj.dca.code_links`† |
| Debt-type sources read by no match run | `nj.atlantic.sheriff_sales`†, `nj.bergen.sheriff_sales`†, `nj.burlington.sheriff_sales`†, `nj.camden.sheriff_sales`†, `nj.cape_may.sheriff_sales`†, `nj.cumberland.sheriff_sales`†, `nj.essex.sheriff_sales`†, `nj.gloucester.sheriff_sales`†, `nj.hudson.sheriff_sales`†, `nj.hunterdon.sheriff_sales`†, `nj.middlesex.sheriff_sales`†, `nj.monmouth.sheriff_sales`†, `nj.morris.sheriff_sales`†, `nj.passaic.sheriff_sales`†, `nj.salem.sheriff_sales`†, `nj.union.sheriff_sales`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file.

Configured-but-blocked / waiting / held: Owner names redacted at source under Daniel's Law (statewide `nj.statewide.parcels` owner blank in bulk; SR-1A grantee blank too per resolve.py comment). NJ Lawyers' Fund payouts behind Imperva. NJ Taxation Top Debtors PDFs retired (2019-20). 16 county sheriff-sale lists loaded but no NJ run reads them; only `NJ-MONMOUTH`. Voter: conditional. Business blocked. Recorder: 3.

#### NM

Parcels: 5 of 33 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: none. Match runs: `NM`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2. Mapped courts not enabled: nmb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `nm.valencia.tax_auction`† |
| Parcel owner rolls | `nm.bernalillo.parcels`†, `nm.chaves.parcels`†, `nm.dona_ana.parcels`, `nm.grant.parcels`, `nm.sandoval.parcels` |
| Permits/code cases/rentals | `nm.albuquerque.building_permits`† |
| Debt-type sources read by no match run | `nm.valencia.tax_auction`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Bankruptcy court RSS; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Statewide parcel services need a token; Santa Fe robots disallow all. Bankruptcy: nmb robots disallow (no NM feed). `nm.valencia.tax_auction` has no debt kind and no run reads it. Business blocked. Voter: governmental/election only. Recorder: 2.

#### NV

Parcels: 3 of 17 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: internal_use_only, no_redistribution. Match runs: `NV-COUNTIES`, `NV-WASHOE`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 4.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Foreclosure / lis pendens / sheriff sale | `nv.las_vegas.abandoned_property_registry`†, `nv.las_vegas.foreclosure_notices_2020`† |
| Tax sale / delinquent property tax / surplus | `nv.washoe.excess_proceeds`† |
| Recorder deeds, mortgages, releases; sales files | `nv.clark.property_sales`† |
| Parcel owner rolls | `nv.clark.parcels`†, `nv.lyon.parcels`†, `nv.washoe.parcels` |
| Bankruptcy court RSS | `us.nvb.rss` |
| Permits/code cases/rentals | `nv.henderson.short_term_rentals`†, `nv.las_vegas.building_permits_archive`†, `nv.las_vegas.code_enforcement`†, `nv.las_vegas.short_term_rentals`† |
| Debt-type sources read by no match run | `nv.las_vegas.foreclosure_notices_2020`†, `nv.washoe.excess_proceeds`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: State parcel copy not redistributable (NRS 250); Clark roll sold ($2,500/$7,500 yr), Las Vegas copy internal use; Washoe licence internal-use + signature clause. NV NSCB recovery-fund awards are prose PDFs, not built. No debt kind loaded (Washoe excess proceeds and LV foreclosure notices have no kind / no run). Business blocked. Voter: election-only. Recorder: 4.

#### NY

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: none. Match runs: `NY`, `NY-NYC-LIENSALE`. Debts by kind (gaps.md): administrative_judgment (1); eviction (1); housing_court_case (1); recorded_judgment_or_lien (2); tax_delinquency (3); tax_warrant (2). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 5. Mapped courts not enabled: nyed, nywd, nyeb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `ny.dtf.tax_warrants` |
| Federal tax liens | `ny.nyc.acris.personal`†, `ny.nyc.acris.real`† |
| Code/municipal liens, admin judgments | `ny.nyc.dof.past_due_charges`†, `ny.nyc.hpd_hwo_charges`†, `ny.nyc.hpd_litigation`, `ny.nyc.hpd_omo_charges`†, `ny.nyc.oath.judgments` |
| HOA/condo liens (ACRIS `LOCC` lien of common charges) | `ny.nyc.acris.real`† |
| Child support | `ny.dtf.child_support_warrants` |
| Civil money judgments (court, recorded, admin) | `ny.nyc.acris.personal`†, `ny.nyc.acris.real`†, `ny.nyc.evictions`, `ny.nyc.oath.judgments` |
| Foreclosure / lis pendens / sheriff sale | `ny.nyc.acris.real`† |
| Tax sale / delinquent property tax / surplus | `ny.abo.state_authority_property`†, `ny.dot.surplus_sold`†, `ny.nyc.dof.past_due_charges`†, `ny.nyc.tax_commission_actions`†, `ny.nyc.tax_lien_sale`, `ny.tompkins.foreclosure_parcels`† |
| Recorder deeds, mortgages, releases; sales files | `ny.nyc.acris.personal`†, `ny.nyc.acris.real`† |
| Parcel owner rolls | `ny.local_rolls.parcels`†, `ny.nyc.dof.condo_units`†, `ny.nyc.parcels`†, `ny.statewide.parcels`† |
| Business registry | `ny.sos.business`†, `ny.sos.name_history` |
| UCC | `ny.nyc.acris.personal`† |
| Bankruptcy court RSS | `us.nynb.rss`, `us.nysb.rss`, `us.nywb.rss`† |
| District court RSS | `us.nynd.rss`†, `us.nysd.rss`† |
| Licences/identifiers | 34: `ny.agm.retail_food_stores`, `ny.dec.guides`, `ny.dec.nuisance_wildlife`, `ny.dmv.driving_schools`, `ny.dmv.facilities`, `ny.dol.apparel_registrations`, `ny.dol.asbestos_individuals`, `ny.dol.contractor_registry`†, `ny.dol.crane_operators`, `ny.dol.elevator_contractors`, `ny.dol.elevator_individuals`, `ny.dol.mold_contractors`, `ny.dol.mold_individuals`, `ny.dos.appearance_businesses`†, `ny.dos.appearance_individuals`, `ny.dos.appraisal_management`, `ny.dos.appraisers`, `ny.dos.home_inspectors`, `ny.dos.notaries`†, `ny.dos.real_estate`†, `ny.dtf.tobacco_retailers`, `ny.dtf.tobacco_wholesalers`, `ny.nyc.dcwp_historical_licenses`, `ny.nyc.dcwp_licenses`†, `ny.nyc.dob_licenses`, `ny.nyc.sbs_certified`, `ny.nysgc.horse_racing`, `ny.nysgc.lottery_retailers`, `ny.ocm.hemp`, `ny.ocm.licenses`, `ny.sla.inactive`, `ny.sla.liquor`†, `ny.sla.pending`, `ny.ucs.attorneys`† |
| Permits/code cases/rentals | 12: `ny.dol.apparel_registrations`, `ny.nyc.dob_ecb_violations`†, `ny.nyc.dob_electrical_permits`†, `ny.nyc.dob_job_filings`†, `ny.nyc.dob_legacy_permits`†, `ny.nyc.dob_permits`†, `ny.nyc.hpd_registration_contacts`†, `ny.nyc.lpc_permits`†, `ny.syracuse.code_violations`†, `ny.syracuse.rental_registry`†, `ny.syracuse.unfit_properties`†, `ny.syracuse.vacant_properties`† |
| Unclaimed property/other person lists | `ny.dec.charter_boat_licenses`†, `ny.nyc.hpd_registration_contacts`† |
| Debt-type sources read by no match run | `ny.abo.state_authority_property`†, `ny.dot.surplus_sold`†, `ny.nyc.acris.personal`†, `ny.nyc.evictions`, `ny.nyc.hpd_hwo_charges`†, `ny.nyc.hpd_omo_charges`† |

Absent (no source): Mechanics liens; Probate/estates/death; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: nyed robots disallow; nyeb, nywd empty feeds. NY court landlord-tenant XML behind Cloudflare; OCA housing tables CC BY-NC-SA (aggregate only). NY money judgments are docketed with County Clerks (CPLR 5018), not in ACRIS, so no free private-judgment source. NY OSC unclaimed owner file needs request. Voter: non-election ban. Recorder: 5.

#### OH

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use, zoning; use tags: attribution_required, no_redistribution, no_resale. Match runs: `OH`, `OH-COUNTIES`. Debts by kind (gaps.md): code_enforcement_charge (2); foreclosure (2); tax_delinquency (12); tax_lien (1). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 3. Mapped courts not enabled: ohnd.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Code/municipal liens, admin judgments | `oh.cincinnati.lot_abatement`, `oh.cleveland.civil_tickets`† |
| Foreclosure / lis pendens / sheriff sale | `oh.stark.civil_sales`†, `oh.stark.foreclosures` |
| Tax sale / delinquent property tax / surplus | `oh.clermont.tax_delinquent`, `oh.cleveland.land_bank`†, `oh.cuyahoga.delinquent_taxes`, `oh.cuyahoga.forfeited_land_sale`, `oh.franklin.delinquent_taxes`†, `oh.franklin.tax_lien_sale`, `oh.greene.delinquent_taxes`, `oh.hamilton.delinquent_taxes`, `oh.lorain.delinquent_taxes`, `oh.lorain.forfeited_land_sale`, `oh.lucas.forfeited_land_sale`, `oh.lucas.land_bank`†, `oh.mahoning.delinquent_taxes`, `oh.mahoning.land_bank`†, `oh.medina.delinquent_taxes`, `oh.stark.delinquent_taxes` |
| Recorder deeds, mortgages, releases; sales files | `oh.clermont.property_sales`†, `oh.cuyahoga.last_transfer`, `oh.cuyahoga.parcel_sales`†, `oh.franklin.transfers_010`†, `oh.franklin.transfers_020_277`†, `oh.franklin.transfers_410_610`†, `oh.stark.property_sales`† |
| Parcel owner rolls | `oh.clermont.parcels`, `oh.cuyahoga.parcels`, `oh.delaware.parcels`†, `oh.fairfield.parcels`, `oh.franklin.parcels`, `oh.greene.parcels`, `oh.holmes.parcels`, `oh.lake.parcels`, `oh.licking.parcels`, `oh.lorain.parcels`, `oh.lucas.parcels`, `oh.mahoning.parcels`, `oh.pickaway.parcels`, `oh.stark.parcels`, `oh.statewide.parcels`†, `oh.summit.parcels`, `oh.tuscarawas.parcels`, `oh.union.parcels`†, `oh.wayne.parcels` |
| Bankruptcy court RSS | `us.ohnb.rss`, `us.ohsb.rss` |
| District court RSS | `us.ohsd.rss`† |
| Permits/code cases/rentals | 13: `oh.cincinnati.building_permits`†, `oh.cincinnati.permit_owner_contacts`†, `oh.cleveland.boardup_permits`†, `oh.cleveland.building_permits`†, `oh.cleveland.building_violations`†, `oh.cleveland.certificates_of_disclosure`†, `oh.cleveland.condemnations`†, `oh.cleveland.demolition_permits`†, `oh.cleveland.rental_registrations`†, `oh.columbus.building_permits`†, `oh.columbus.code_enforcement`†, `oh.franklin.auditor_permits`†, `oh.franklin.rental_contacts`† |
| Unclaimed property/other person lists | `oh.cincinnati.permit_owner_contacts`†, `oh.cleveland.rental_registrations`†, `oh.commerce.unclaimed_funds_owners`† |
| Debt-type sources read by no match run | `oh.cleveland.civil_tickets`†, `oh.cleveland.land_bank`†, `oh.lucas.land_bank`†, `oh.mahoning.land_bank`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; HOA/condo liens; Child support; Civil money judgments; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Statewide public view withholds owner names (placeholder) and values, so owners come county by county. ohnd robots disallow. Voter: `oh.sos.voter_file` written ('built, waiting on file'): all ohiosos.gov hosts 403 'Website Maintenance'. Business registry blocked (Cloudflare maintenance). Franklin certificates of judgment need request; Franklin Municipal Court eviction CSVs robots-disallowed; OH LFCP has no per-claim table. Mahoning county 'ALL TAX DELINQUENT PARCELS' (25,464) awaits owner decision vs `oh.mahoning.delinquent_taxes`. Remaining county unclaimed notices 404. Recorder: 3.

#### OK

Parcels: 3 of 77 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use; use tags: no_resale. Match runs: `OK`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Recorder deeds, mortgages, releases; sales files | `ok.oklahoma.deed_filings`† |
| Parcel owner rolls | `ok.canadian.parcels`, `ok.oklahoma.parcels`, `ok.tulsa.parcels`† |
| Bankruptcy court RSS | `us.okeb.rss`, `us.oknb.rss`, `us.okwb.rss` |
| Unclaimed property/other person lists | `ok.treasurer.unclaimed_insurance`†, `ok.treasurer.unclaimed_property`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels 3 of 77; Cleveland/Comanche no owner layer. No debt list. Oklahoma bars bulk distribution of court data (2009 order). Business blocked. Voter: closed 2025. Recorder: 2.

#### OR

Parcels: 9 of 36 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: attribution_required, no_resale. Match runs: `OR`. Debts by kind (gaps.md): statutory_lien (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Federal tax liens | `or.sos.ucc`† |
| Recorder deeds, mortgages, releases; sales files | `or.jackson.latest_sales`† |
| Parcel owner rolls | `or.deschutes.parcels`, `or.jackson.parcels`, `or.josephine.parcels`†, `or.klamath.parcels`†, `or.lane.parcels`, `or.marion.parcels`†, `or.multnomah.parcels`, `or.umatilla.parcels`†, `or.yamhill.parcels`† |
| Business registry | `or.sos.business` |
| UCC | `or.sos.ucc`† |
| Bankruptcy court RSS | `us.orb.rss` |
| Licences/identifiers | `or.bcd.licenses`†, `or.ccb.licenses`†, `or.olcc.cannabis`, `or.olcc.liquor`†, `or.sos.notaries` |
| Permits/code cases/rentals | `or.portland.residential_permits`† |
| Debt-type sources read by no match run | `or.sos.ucc`† |

Absent (no source): State tax liens/warrants; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Probate/estates/death; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Owners in Washington/Clackamas/Multnomah/Lane only in paid RLIS/RLID. DOR delinquent taxpayer list (>= $50k) only inside Revenue Online app: held. `or.sos.ucc` loaded but no run reads it. Voter: commercial ban. Recorder: 3. Unclaimed: needs request.

#### PA

Parcels: 14 of 67 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use, zoning; use tags: none. Match runs: `PA`, `PA-ALLEGHENY`, `PA-WASHINGTON`. Debts by kind (gaps.md): administrative_order (2); code_enforcement_charge (1); foreclosure (2); tax_delinquency (12); tax_lien (2). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2. Mapped courts not enabled: pamd, pamb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `pa.dli.uc_liens` |
| Code/municipal liens, admin judgments | `pa.philadelphia.li_fines` |
| Civil money judgments (court, recorded, admin) | `pa.dli.bllc_noncompliance`, `pa.dli.bwc_noncompliance` |
| Foreclosure / lis pendens / sheriff sale | `pa.allegheny.foreclosures`, `pa.allegheny.sheriff_sales`†, `pa.lehigh.sheriff_sales`†, `pa.montgomery.sheriff_sales`†, `pa.philadelphia.sheriff_sales`†, `pa.washington.sheriff_sales` |
| Tax sale / delinquent property tax / surplus | `pa.allegheny.delinquent_real_estate_taxes`†, `pa.allegheny.tax_liens`, `pa.berks.upset_sale_unsold`, `pa.cumberland.tax_sales`, `pa.montgomery.judicial_sale`, `pa.montgomery.upset_sale`, `pa.philadelphia.tax_delinquencies`, `pa.pittsburgh.tax_delinquency`†, `pa.pittsburgh.treasury_sales`†, `pa.washington.judicial_sales`, `pa.washington.repository_sales`, `pa.washington.upset_sales`, `pa.west_chester.upset_sale` |
| Recorder deeds, mortgages, releases; sales files | `pa.allegheny.property_sales`†, `pa.philadelphia.rtt` |
| Parcel owner rolls | `pa.allegheny.assessments`†, `pa.allegheny.parcels`†, `pa.berks.parcels`, `pa.bucks.parcels`, `pa.chester.parcels`, `pa.cumberland.parcels`, `pa.erie.parcels`, `pa.franklin.parcels`, `pa.lancaster.parcels`, `pa.luzerne.parcels`†, `pa.mercer.parcels`†, `pa.montgomery.parcels`, `pa.philadelphia.parcels`, `pa.washington.parcels`, `pa.york.parcels` |
| Business registry | `pa.dos.business`† |
| Bankruptcy court RSS | `us.paeb.rss`, `us.pawb.rss` |
| District court RSS | `us.paed.rss`†, `us.pawd.rss`† |
| Licences/identifiers | `pa.dobs.non_depository`, `pa.philadelphia.business_licenses`, `pa.pittsburgh.licenses` |
| Permits/code cases/rentals | 7: `pa.philadelphia.appeals`†, `pa.philadelphia.clean_seal`†, `pa.philadelphia.demolitions`†, `pa.philadelphia.permits`, `pa.philadelphia.violations`†, `pa.pittsburgh.condemned_properties`†, `pa.pittsburgh.pli_permits`† |
| Debt-type sources read by no match run | `pa.allegheny.sheriff_sales`†, `pa.lehigh.sheriff_sales`†, `pa.montgomery.sheriff_sales`†, `pa.philadelphia.sheriff_sales`† |

Absent (no source): Federal tax liens; Mechanics liens; HOA/condo liens; Child support; UCC; Probate/estates/death; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: pamb robots disallow; pamd empty. Prothonotary judgment indexes need records requests (no free bulk); myPATH lien publication is a search portal. PA Bulletin unclaimed notices robots `Disallow: /`. Four county sheriff-sale lists (Allegheny, Lehigh, Montgomery, Philadelphia) in no run. Voter: commercial ban. Recorder: 2 ($0.50/page).

#### RI

Parcels: statewide; owner names no, values no, mailing no; fields mapped: owner, value; use tags: none. Match runs: **none**. Debts by kind (gaps.md): —. Voter-file law (reports): allowed with conditions. Recorder-request score (reports, 1-5): 3.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `ri.providence.parcels`†, `ri.statewide.parcels`† |
| Business registry | `ri.sos.business` |
| Bankruptcy court RSS | `us.rib.rss` |
| Unclaimed property/other person lists | `ri.providence.unclaimed_property`† |
| Statewide zoning/ordinance links | `ri.statewide.zoning`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file.

Configured-but-blocked / waiting / held: No match run in resolve.STATES. Statewide parcel layer has no owners/values (RIGIS tax-parcel host unreachable); `ri.providence.parcels` registered. Division of Taxation Top 100 delinquents behind Cloudflare: held. Voter: conditional. Recorder: 3 (39 municipal clerks). Unclaimed: needs request.

#### SC

Parcels: 13 of 46 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use, zoning; use tags: internal_use_only, no_redistribution, no_resale. Match runs: `SC`. Debts by kind (gaps.md): tax_delinquency (3). Voter-file law (reports): allowed with conditions. Recorder-request score (reports, 1-5): 3. Mapped courts not enabled: scd.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `sc.beaufort.delinquent_taxes`†, `sc.horry.delinquent_tax_sale`, `sc.york.tax_sale` |
| Recorder deeds, mortgages, releases; sales files | `sc.spartanburg.last_deed`†, `sc.york.last_deed`† |
| Parcel owner rolls | `sc.beaufort.parcels`, `sc.berkeley.parcels`, `sc.charleston.parcels`, `sc.dorchester.parcels`, `sc.georgetown.parcels`, `sc.greenville.parcels`, `sc.horry.parcels`, `sc.lancaster.parcels`, `sc.lexington.parcels`, `sc.pickens.parcels`, `sc.spartanburg.parcels`, `sc.sumter.parcels`, `sc.york.parcels` |
| Bankruptcy court RSS | `us.scb.rss` |
| Licences/identifiers | `sc.columbia.business_licenses` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Business registry; UCC; Probate/estates/death; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: scd robots disallow (scb enabled). SC DOR top delinquent taxpayers served by MyDORWAY: proxy-blocked here. Statewide tax-lien registry search-only. Lexington delinquent list is 2023 (stale). Voter: SC electors only, conditional. Recorder: 3. Unclaimed: needs request.

#### SD

Parcels: 6 of 66 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, homestead, land use; use tags: none. Match runs: `SD`. Debts by kind (gaps.md): tax_lien (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `sd.dor.top_delinquent_business`† |
| Parcel owner rolls | `sd.beadle.parcels`†, `sd.codington.parcels`†, `sd.lincoln.parcels`, `sd.miner.parcels`†, `sd.minnehaha.parcels`, `sd.pennington.parcels` |
| Bankruptcy court RSS | `us.sdb.rss` |

Absent (no source): Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Parcels 6 of 66; Brown/Brookings none; Pennington owner names split (surnames only); Minnehaha firewall. Voter: commercial ban. Recorder: 2. Unclaimed: barred.

#### TN

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: agency_use_stated, internal_use_only, no_redistribution. Match runs: `TN`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Recorder deeds, mortgages, releases; sales files | `tn.rutherford.last_sale`† |
| Parcel owner rolls | `tn.davidson.parcels`, `tn.hamilton.parcels`, `tn.owners.parcels`†, `tn.rutherford.parcels`, `tn.statewide.parcels`†, `tn.washington.parcels`, `tn.williamson.parcels`† |
| Bankruptcy court RSS | `us.tneb.rss`, `us.tnmb.rss`, `us.tnwb.rss` |
| Permits/code cases/rentals | `tn.nashville.building_permits`†, `tn.nashville.short_term_rental_permits`†, `tn.nashville.trade_permits`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Business registry; UCC; Probate/estates/death; Licences/identifiers; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list. Statewide land-use layer has no owners; owners come from `tn.owners.parcels` (Comptroller 'Public Use' layer, 'intended for state agencies with approved access', loaded for internal use on owner decision 2026-11-25). Shelby Cloudflare; Knox 401; Williamson/Clarksville proxy-blocked. Business blocked. Voter: political only. Recorder: citizens-only blocker (1).

#### TX

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: none. Match runs: `TX-COUNTIES`, `TX-DALLAS`, `TX-HARRIS`, `TX-TARRANT`, `TX-TRAVIS`. Debts by kind (gaps.md): administrative_order (2); court_judgment (5); tax_delinquency (4). Voter-file law (reports): allowed with conditions. Recorder-request score (reports, 1-5): 4. Mapped courts not enabled: txnd, txsb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Civil money judgments (court, recorded, admin) | `tx.harris.district.civil_judgments`, `tx.harris.jp.civil_judgments`, `tx.harris.jp.judgments`†, `tx.harris.tax_judgments`, `tx.tabc.credit_law_delinquent`, `tx.tceq.administrative_orders`, `tx.tceq.civil_judgments` |
| Tax sale / delinquent property tax / surplus | `tx.dallas.tax_roll_delinquent`†, `tx.harris.delinquent_taxes`, `tx.harris.tax_judgments`, `tx.tabc.credit_law_delinquent`, `tx.tarrant.tax_roll_delinquent`†, `tx.travis.tax_delinquent`† |
| Recorder deeds, mortgages, releases; sales files | `tx.williamson.cad_last_transfer`† |
| Parcel owner rolls | `tx.collin.parcels`, `tx.dallas_city.parcels`, `tx.montgomery.parcels`, `tx.statewide.parcels`, `tx.travis.parcels`, `tx.williamson.parcels` |
| Bankruptcy court RSS | `us.txeb.rss`, `us.txnb.rss`, `us.txwb.rss` |
| District court RSS | `us.txed.rss`†, `us.txsd.rss`†, `us.txwd.rss`† |
| Licences/identifiers | 16: `tx.college_station.liquor_licenses`, `tx.cpa.franchise_taxpayers`†, `tx.cpa.fuels_taxpayers`, `tx.cpa.sales_tax_permits`†, `tx.sos.notaries`, `tx.tabc.licenses`, `tx.tabc.tac_permits`, `tx.tdi.agencies`†, `tx.tdi.agents`†, `tx.tdi.surplus_lines`, `tx.tdlr.licenses`†, `tx.tmb.licenses`, `tx.trec.easement_agents`, `tx.trec.inspectors`, `tx.trec.real_estate`, `tx.txrc.licensees` |
| Permits/code cases/rentals | `tx.austin.construction_permits`†, `tx.college_station.permits`†, `tx.collin.cad_building_permits`†, `tx.fort_worth.development_permits`†, `tx.tabc.tac_permits`, `tx.williamson.cad_building_permits`† |
| Unclaimed property/other person lists | `tx.college_station.unclaimed_property`†, `tx.comptroller.unclaimed_property`† |
| Debt-type sources read by no match run | `tx.harris.jp.judgments`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Foreclosure / lis pendens / sheriff sale; Business registry; UCC; Probate/estates/death; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: txnd robots disallow; txsb 404. Harris County Clerk foreclosure notices: no open copy. Abstract-of-judgment indexes (Tarrant, Fort Bend) need records requests. Dallas JP eviction list 404. Collin permits 82ee-gbj5 proxy-blocked. Comptroller unclaimed statewide file by emailed request. SOS business registry paid. `tx.harris.jp.judgments` (older Harris JP adapter) in no run. Voter: conditional. Recorder: 4.

#### UT

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: none. Match runs: `UT`. Debts by kind (gaps.md): tax_delinquency (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2. Mapped courts not enabled: utb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `ut.box_elder.tax_sale`† |
| Parcel owner rolls | `ut.lir.parcels`†, `ut.salt_lake.parcels`, `ut.statewide.parcels`†, `ut.utah.parcels` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Bankruptcy court RSS; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: utb robots disallow (no UT bankruptcy feed). Utah County tax-sale layer 401. Voter: political only. Recorder: 2. Unclaimed: barred.

#### VA

Parcels: 22 of 133 counties; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: attribution_required, no_redistribution, no_resale, planning_research_only. Match runs: `VA-COUNTIES`, `VA-RICHMOND`. Debts by kind (gaps.md): tax_delinquency (3). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `va.fauquier.delinquent_taxes`, `va.norfolk.tax_delinquent`†, `va.richmond.tax_delinquent`†, `va.virginia_beach.delinquent_taxes` |
| Recorder deeds, mortgages, releases; sales files | `va.fairfax.real_estate_sales`†, `va.lynchburg.last_sale`†, `va.norfolk.property_transfers`†, `va.virginia_beach.property_sales`† |
| Parcel owner rolls | `va.albemarle.parcels`, `va.alexandria_city.parcels`, `va.chesapeake_city.parcels`, `va.chesterfield.parcels`, `va.fauquier.parcels`, `va.franklin_city.parcels`, `va.gloucester.parcels`, `va.isle_of_wight.parcels`, `va.james_city.parcels`, `va.loudoun.parcels`, `va.lynchburg_city.parcels`, `va.newport_news_city.parcels`, `va.norfolk_city.parcels`, `va.portsmouth_city.parcels`†, `va.prince_william.parcels`, `va.richmond_city.parcels`†, `va.roanoke_county.parcels`†, `va.spotsylvania.parcels`, `va.suffolk_city.parcels`, `va.virginia_beach_city.parcels`, `va.williamsburg_city.parcels`, `va.york.parcels` |
| Bankruptcy court RSS | `us.vaeb.rss`, `us.vawb.rss` |
| Licences/identifiers | `va.norfolk.business_licenses`, `va.norfolk.short_term_rentals`†, `va.richmond.business_licenses` |
| Permits/code cases/rentals | 7: `va.fairfax.building_records`†, `va.lynchburg.building_permits`†, `va.lynchburg.code_violations`†, `va.norfolk.code_violations`†, `va.norfolk.permits`†, `va.norfolk.short_term_rentals`†, `va.virginia_beach.building_permit_applications`† |
| Debt-type sources read by no match run | `va.norfolk.tax_delinquent`†, `va.virginia_beach.delinquent_taxes` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Business registry; UCC; Probate/estates/death; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Statewide VGIN robots disallow /arcgis/ (and no owners); Fairfax, Arlington, Chesapeake, Hampton, Poquoson publish no owner names; Newport News owners only in app backend. Norfolk and Virginia Beach delinquent lists loaded but no run reads them. Business blocked. Voter: enumerated recipients only. Recorder: citizens-only blocker (1).

#### VT

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: none. Match runs: `VT`. Debts by kind (gaps.md): tax_delinquency (2). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 2.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| State tax liens/warrants | `vt.tax.top100_businesses`, `vt.tax.top100_individuals` |
| Recorder deeds, mortgages, releases; sales files | `vt.tax.property_transfers`†, `vt.tax.property_transfers_archive`† |
| Parcel owner rolls | `vt.statewide.parcels`† |
| Bankruptcy court RSS | `us.vtb.rss` |
| Licences/identifiers | `vt.dfs.licenses`† |
| Statewide zoning/ordinance links | `vt.statewide.zoning`† |

Absent (no source): Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Business registry; UCC; Probate/estates/death; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists.

Configured-but-blocked / waiting / held: Business blocked. Voter: commercial ban. Recorder: 2 (~246 town clerks).

#### WA

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use, zoning; use tags: no_commercial_name_address_lists, no_redistribution. Match runs: `WA`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 1. Mapped courts not enabled: wawb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `wa.king.tax_foreclosure_parcels`†, `wa.seattle.city_properties`† |
| Recorder deeds, mortgages, releases; sales files | `wa.benton.sales_history`†, `wa.grant.parcel_sales`† |
| Parcel owner rolls | `wa.grant.parcels`†, `wa.island.parcels`†, `wa.kitsap.parcels`†, `wa.snohomish.parcels`, `wa.spokane.parcels`, `wa.statewide.parcels`†, `wa.thurston.parcels`, `wa.whatcom.parcels`† |
| Bankruptcy court RSS | `us.waeb.rss` |
| Licences/identifiers | 11: `wa.boa.cpa_firms`, `wa.boa.cpas`†, `wa.dcyf.childcare_centers`, `wa.doh.health_credentials`, `wa.dol.fuel_tax`, `wa.dol.transportation_businesses`, `wa.everett.business_licenses`, `wa.lcb.cannabis_renewals`, `wa.lcb.liquor_renewals`, `wa.lni.contractors`†, `wa.seattle.business_licenses`† |
| Permits/code cases/rentals | `wa.pierce.permits`†, `wa.seattle.building_permits`†, `wa.seattle.code_complaints`†, `wa.seattle.rental_registration`†, `wa.seattle.short_term_rentals`†, `wa.tacoma.code_violations`† |
| Unclaimed property/other person lists | `wa.seattle.rental_registration`† |
| Statewide zoning/ordinance links | `wa.statewide.zoning`† |
| Debt-type sources read by no match run | `wa.king.tax_foreclosure_parcels`†, `wa.seattle.city_properties`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Business registry; UCC; Probate/estates/death; Voter file.

Configured-but-blocked / waiting / held: No debt kind loaded (`wa.king.tax_foreclosure_parcels` has no kind, no run). Public statewide parcels have no owners; King, Pierce, Clark publish none. King sales file EXTR_RPSale.csv needs RCW 42.56.070(9) acknowledgement: legal read, not loaded. DOR delinquent list no longer published (warrants filed with Superior Courts). wawb robots ambiguous, left off. Voter: commercial ban. Recorder: commercial-list blocker (1). Business blocked.

#### WI

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value, land use; use tags: none. Match runs: `WI-MILWAUKEE`. Debts by kind (gaps.md): foreclosure (1); tax_delinquency (1). Voter-file law (reports): allowed. Recorder-request score (reports, 1-5): 2. Mapped courts not enabled: wiwb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Foreclosure / lis pendens / sheriff sale | `wi.milwaukee.foreclosure_sales` |
| Tax sale / delinquent property tax / surplus | `wi.milwaukee.delinquent_taxes` |
| Recorder deeds, mortgages, releases; sales files | `wi.milwaukee.foreclosure_sales` |
| Parcel owner rolls | `wi.statewide.parcels` |
| Bankruptcy court RSS | `us.wieb.rss` |
| Unclaimed property/other person lists | `wi.madison.outstanding_checks`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Only `WI-MILWAUKEE` run. wiwb robots disallow. WI RETR moved behind My Tax Account login. WI DNR contamination liens not found as a list. Voter: `wi.wec.voter_file` written, awaiting file (Badger Voters MFA account). Business blocked. Recorder: 2.

#### WV

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, value; use tags: none. Match runs: `WV`. Debts by kind (gaps.md): tax_delinquency (1). Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 4. Mapped courts not enabled: wvnd, wvsd, wvnb.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Tax sale / delinquent property tax / surplus | `wv.bluefield.tax_delinquent`†, `wv.statewide.delinquent`† |
| Parcel owner rolls | `wv.monongalia.assessor.parcelweb`†, `wv.statewide.parcels`† |
| Bankruptcy court RSS | `us.wvnb.rss`, `us.wvsb.rss`† |
| District court RSS | `us.wvnd.rss`† |
| Debt-type sources read by no match run | `wv.statewide.delinquent`† |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: Pilot state. us.wvnd.rss answered HTTP 500 (2026-11-23/26); wvsd feed empty. `wv.statewide.delinquent` loaded but the WV run reads only `wv.bluefield.tax_delinquent`. WV assessment valid-from date is a TODO(Brandon) (config/sources.yaml). Business blocked. Voter: non-commercial. Recorder: 4 (Harrison on pilot list). Unclaimed: needs request.

#### WY

Parcels: statewide; owner names yes, values yes, mailing yes; fields mapped: owner, address, value; use tags: none. Match runs: `WY`. Debts by kind (gaps.md): —. Voter-file law (reports): prohibited/closed. Recorder-request score (reports, 1-5): 4.

| Category | Loaded/registered source ids (†: not built in this container lake) |
|---|---|
| Parcel owner rolls | `wy.statewide.parcels` |
| Bankruptcy court RSS | `us.wyb.rss` |

Absent (no source): State tax liens/warrants; Federal tax liens; Mechanics liens; Code/municipal liens, admin judgments; HOA/condo liens; Child support; Civil money judgments; Foreclosure / lis pendens / sheriff sale; Tax sale / delinquent property tax / surplus; Recorder deeds, mortgages, releases; sales files; Business registry; UCC; Probate/estates/death; Licences/identifiers; Permits/code cases/rentals; Voter file; Unclaimed property/other person lists; Statewide zoning/ordinance links.

Configured-but-blocked / waiting / held: No debt list: DOR excise delinquent lists on Google Drive (robots disallow downloads): held. Business blocked. Voter: political only. Recorder: 4. Unclaimed: needs request.
### Inferences
- The repo is a parcel-and-owner backbone with debt overlays concentrated in ~12 states (FL, NY, PA, OH, TX, IL, MI, MD, CA, AZ, NJ, CO). In 30+ states a match run can only surface national debts (SBA charge-offs, federal civil judgments) against local owners, because the state has no local debt list in any run.
- Private-creditor money judgments (the buyer's core inventory) exist only for FL (Hillsborough civil cases/garnishments, Citrus civil, Hernando/Hillsborough/Putnam recorded judgments) and TX (Harris JP and District civil judgments; TCEQ AG judgments; Harris tax judgments). Everything else in "Judg" is government-creditor (NJ DOL, MD MHIC, NYC OATH, TCEQ) or a lead feed without amounts (`ga.fulton.superior_pending_civil`).
- Abstracts/certificates/transcripts of judgment: none loaded anywhere (TX abstracts, OH certificates, PA prothonotary indexes are "needs request").
- 71 debt-type sources are loaded but read by no match run (listed per state); the largest clusters are 16 NJ county sheriff-sale lists, 7 IL (Cook tax sale/scavenger/recorder foreclosures/Chicago scofflaws), 6 NY (ACRIS personal, NYC evictions, HPD charges, NYS surplus), 4 PA sheriff-sale lists, 4 OH land-bank/tickets. Wiring these is configuration, not data acquisition.

### Gaps
- Classification is heuristic (by id keyword/debt kind). E.g., `ny.nyc.acris.real` also carries `JUDG` (title judgments mapped to `COURT_ORDER`, not money judgments) and lis-pendens-like documents were not verified in its map; Florida `LN` may include HOA claims of lien as well as mechanics liens, but the index cannot tell.
- Whether each registered source is actually populated in the hosted lake was not checked; the † marks only reflect this container's `data/lake`.
- Phone/email/EIN availability per state licence file was not enumerated field by field (phones appear in at least ~40 licence/person-list configs per a grep; identifiers join through `src/equity/matching/graph.py`, where phone matches are review-only).

## Which states have a match run in resolve.py STATES, and with which run keys?

### Takeaway
`resolve.STATES` has 72 run keys covering 49 jurisdictions; **HI and RI have no run** even though both have registered parcel/owner sources. 24 run keys read **no** state debt list (owners only, plus national debts/courts), and only two runs read state court feeds (`FL`, `TX-HARRIS`).

### Cited Findings
- Run keys by state (72): AK; AL; AR; AZ-COCHISE, AZ-COUNTIES, AZ-MARICOPA, AZ-PIMA; CA; CO; CT; DC; DE; FL; GA; IA; ID; IL-COLLAR, IL-COOK, IL-COUNTIES; IN, IN-STJOSEPH; KS; KY; LA-COUNTIES, LA-EBR, LA-LAFAYETTE, LA-NOLA; MA; MD-BALTIMORE, MD-COUNTIES, MD-PRINCE-GEORGES; ME; MI-COUNTIES, MI-DETROIT; MN; MO; MS-HARRISON; MT; NC; ND; NE-COUNTIES, NE-DOUGLAS; NH; NJ-MONMOUTH; NM; NV-COUNTIES, NV-WASHOE; NY, NY-NYC-LIENSALE; OH, OH-COUNTIES; OK; OR; PA, PA-ALLEGHENY, PA-WASHINGTON; SC; SD; TN; TX-COUNTIES, TX-DALLAS, TX-HARRIS, TX-TARRANT, TX-TRAVIS; UT; VA-COUNTIES, VA-RICHMOND; VT; WA; WI-MILWAUKEE; WV; WY — [resolve.py](/home/user/equity/src/equity/matching/resolve.py)
- Every run additionally reads: `FEDERAL_COURTS` = `us.fjc.idb.civil_judgments`, `us.fjc.idb.direct.civil_judgments`, `us.epa.echo.judicial_cases` (matched in the owners' counties); `FEDERAL_DEBTS` = `us.sba.chargeoffs`, `us.sba.ppp_chargeoffs`; its state's enabled bankruptcy RSS feeds (`bankruptcy.sources_for`); and optional `NATIONAL_REGISTRIES` (`us.cms.nppes`, `us.dol.msha_mines`, five `us.fcc.uls_*`, `us.fmcsa.carrier_census`, `us.irs.990_officers`, `us.sec.form_d`, `us.sec.iapd_advisers`, `us.sec.insiders`, `us.senate.lda_registrants`) plus that state's licence boards — [resolve.py lines 1601-1607, 2005-2045](/home/user/equity/src/equity/matching/resolve.py)
- Owners-only runs (no state debtor source): AL, AR, IA, ID, IL-COLLAR, IL-COUNTIES, KS, KY, LA-COUNTIES, LA-EBR, LA-LAFAYETTE, MA, ME, MT, ND, NH, NM, NV-COUNTIES, NV-WASHOE, OK, OR, TN, WA, WY — [resolve.py](/home/user/equity/src/equity/matching/resolve.py)
- Partial-state runs only: MS (`MS-HARRISON`), NJ (`NJ-MONMOUTH`), WI (`WI-MILWAUKEE`); NJ's comment says "NJ wage-theft lists name employers; Monmouth's parcel layer names owners (SR-1A is blank)" — [resolve.py line 1966](/home/user/equity/src/equity/matching/resolve.py)
- Full run table (debtor sources, state courts, owner-layer count, other inputs):

| Run key | Debtor sources | State court sources | Owners (n) | Other inputs |
|---|---|---|---|---|
| `AK` | `ak.fairbanks_north_star.tax_foreclosures` | — | 5 | parcel_on_lien |
| `AL` | — (owners only; national debts/courts) | — | 16 | deeds: `al.houston.last_deed`, `al.lauderdale.last_deed` |
| `AR` | — (owners only; national debts/courts) | — | 2 | — |
| `AZ-COCHISE` | `az.cochise.tax_liens`, `az.cochise.tax_deed_auction` | — | 1 | parcel_on_lien |
| `AZ-COUNTIES` | `az.coconino.tax_liens`, `az.navajo.back_tax_auction`, `az.yavapai.tax_sale` | — | 12 | parcel_on_lien |
| `AZ-MARICOPA` | `az.maricopa.unsold_tax_liens` | — | 1 | parcel_on_lien |
| `AZ-PIMA` | `az.tucson.code_liens` | — | 1 | — |
| `CA` | `ca.cdtfa.top500`, `ca.ftb.top500_corporate`, `ca.ftb.top500_personal`, `ca.los_angeles.defaulted_tax`, `ca.los_angeles.registered_foreclosures` | — | 5 | record_owners: `ca.san_jose.building_permits_active`, `ca.san_jose.building_permits_expired`, `ca.san_jose.building_permits_under_inspection`; parcel_on_lien |
| `CO` | `co.douglas.tax_lien_sale`, `co.lake.tax_lien_sale`, `co.saguache.tax_lien_sale`, `co.sos.ucc` | — | 1 | deeds: `co.adams.property_sales`, `co.denver.property_sales`, `co.douglas.property_sales`; registries: `co.sos.business`; parcel_on_lien |
| `CT` | `ct.sots.liens` | — | 1 | deeds: `ct.cama.sales`; registries: `ct.sos.business`; street_town |
| `DC` | `dc.otr.delinquent_taxes` | — | 1 | registries: `dc.dlcp.business`; record_owners: `dc.dob.building_permits`, `dc.otr.vacant_blighted`; parcel_on_lien |
| `DE` | `de.revenue.top_delinquent_personal`, `de.revenue.top_delinquent_business` | — | 3 | — |
| `FL` | `fl.hillsborough.or`, `fl.dor.tax_warrants`, `fl.hernando.or`, `fl.putnam.or`, `fl.broward.tax_certificates`, `fl.lee.nuisance_liens`, `fl.miami_dade.code_liens`, `fl.miami_dade.code_collections`, `fl.miami_dade.waste_judgments`, `fl.miami_dade.building_liens` | `fl.hillsborough.civil.cases`, `fl.citrus.civil` | 1 | deeds: `fl.hillsborough.or`, `fl.hernando.or`, `fl.putnam.or`; record_owners: `fl.cape_coral.building_permits`, `fl.miami_dade.building_permits`, `fl.orlando.permit_applications`; writs: `fl.hillsborough.garnishment`; parcel_on_lien |
| `GA` | `ga.albany.delinquent_taxes`, `ga.gwinnett.delinquent_taxes`, `ga.dekalb.delinquent_taxes`, `ga.richmond.delinquent_taxes` | — | 14 | parcel_on_lien |
| `IA` | — (owners only; national debts/courts) | — | 8 | registries: `ia.sos.business` |
| `ID` | — (owners only; national debts/courts) | — | 1 | — |
| `IL-COLLAR` | — (owners only; national debts/courts) | — | 4 | — |
| `IL-COOK` | `il.chicago.doah_judgments`, `il.chicago.doe_judgments`, `il.chicago.vacant_building_judgments` | — | 1 | deeds: `il.cook.sales`, `il.ptax.transfers`; street_town |
| `IL-COUNTIES` | — (owners only; national debts/courts) | — | 5 | — |
| `IN` | `in.delaware.tax_sale`, `in.delaware.tax_sale_results`, `in.st_joseph.tax_sale` | — | 4 | deeds: `in.st_joseph.transfer_history`; record_owners: `in.dlgf.sales_disclosures`; parcel_on_lien |
| `IN-STJOSEPH` | `in.st_joseph.tax_sale` | — | 1 | deeds: `in.st_joseph.transfer_history`; parcel_on_lien |
| `KS` | — (owners only; national debts/courts) | — | 4 | — |
| `KY` | — (owners only; national debts/courts) | — | 4 | — |
| `LA-COUNTIES` | — (owners only; national debts/courts) | — | 4 | — |
| `LA-EBR` | — (owners only; national debts/courts) | — | 1 | — |
| `LA-LAFAYETTE` | — (owners only; national debts/courts) | — | 1 | — |
| `LA-NOLA` | `la.nola.code_hearing_judgments` | — | 1 | record_owners: `la.nola.permits`; parcel_on_lien |
| `MA` | — (owners only; national debts/courts) | — | 1 | — |
| `MD-BALTIMORE` | `md.baltimore_city.citation_liens`, `md.baltimore_city.in_rem_candidates`, `md.baltimore_city.tax_lien_certificate_sale`, `md.baltimore_city.tax_sale_2026` | — | 1 | deeds: `md.sdat.transfers_1`, `md.sdat.transfers_2`, `md.sdat.transfers_3`; parcel_on_lien |
| `MD-COUNTIES` | `md.st_marys.tax_sale` | — | 7 | parcel_on_lien |
| `MD-PRINCE-GEORGES` | `md.prince_georges.foreclosures` | — | 1 | parcel_on_lien |
| `ME` | — (owners only; national debts/courts) | — | 1 | — |
| `MI-COUNTIES` | `mi.eaton.tax_foreclosure_sale`, `mi.kalamazoo.delinquent_2024`, `mi.kalamazoo.delinquent_taxes`, `mi.kalamazoo.foreclosed_2022`, `mi.kalamazoo.forfeited_2018`, `mi.kalamazoo.forfeited_2020`, `mi.kalamazoo.forfeited_2023`, `mi.kalamazoo.forfeited_2024`, `mi.kalamazoo.forfeited_parcels`, `mi.lenawee.tax_sale` | — | 10 | parcel_on_lien |
| `MI-DETROIT` | `mi.detroit.blight_judgments` | — | 1 | deeds: `mi.detroit.property_sales`; record_owners: `mi.detroit.demolition_permits`, `mi.detroit.trades_permits`, `mi.detroit.vacant_property_registrations`; parcel_on_lien |
| `MN` | `mn.carlton.tax_forfeited_land_sale`, `mn.dakota.sheriff_sales`, `mn.mille_lacs.tax_forfeited_land`, `mn.wright.tax_forfeited_land` | — | 2 | deeds: `mn.grant.parcel_sales`, `mn.isanti.parcel_sales`, `mn.polk.parcel_sales`; parcel_on_lien |
| `MO` | `mo.st_louis_county.post_third_sale` | — | 5 | parcel_on_lien |
| `MS-HARRISON` | `ms.harrison.tax_sale_2026`, `ms.harrison.tax_sale_parcels` | — | 1 | parcel_on_lien |
| `MT` | — (owners only; national debts/courts) | — | 1 | — |
| `NC` | `nc.guilford.tax_delinquent`, `nc.buncombe.unpaid_bills`, `nc.charlotte.municipal_liens`, `nc.pitt.delinquent_taxes` | — | 1 | record_owners: `nc.raleigh.building_permits`; parcel_on_lien |
| `ND` | — (owners only; national debts/courts) | — | 1 | — |
| `NE-COUNTIES` | `ne.dor.delinquent_real_property`, `ne.dor.delinquent_taxpayers` | — | 5 | parcel_on_lien |
| `NE-DOUGLAS` | `ne.douglas.tax_liens`, `ne.dor.delinquent_taxpayers` | — | 2 | parcel_on_lien |
| `NH` | — (owners only; national debts/courts) | — | 1 | — |
| `NJ-MONMOUTH` | `nj.dol.wage_watchlist`, `nj.dol.wall` | — | 1 | — |
| `NM` | — (owners only; national debts/courts) | — | 5 | — |
| `NV-COUNTIES` | — (owners only; national debts/courts) | — | 2 | record_owners: `nv.las_vegas.abandoned_property_registry` |
| `NV-WASHOE` | — (owners only; national debts/courts) | — | 1 | — |
| `NY` | `ny.dtf.child_support_warrants`, `ny.dtf.tax_warrants`, `ny.nyc.acris.real`, `ny.nyc.hpd_litigation`, `ny.nyc.oath.judgments`, `ny.tompkins.foreclosure_parcels` | — | 3 | deeds: `ny.nyc.acris.real`; mortgages: `ny.nyc.acris.real`; registries: `ny.sos.business`, `ny.sos.name_history`; record_owners: `ny.nyc.dob_permits`, `ny.nyc.dob_job_filings`, `ny.nyc.dob_legacy_permits`, `ny.nyc.dob_electrical_permits`, `ny.nyc.lpc_permits`, `ny.nyc.tax_commission_actions`; links: `ny.nyc.dof.condo_units` |
| `NY-NYC-LIENSALE` | `ny.nyc.tax_lien_sale`, `ny.nyc.dof.past_due_charges` | — | 2 | parcel_on_lien |
| `OH` | `oh.cincinnati.lot_abatement`, `oh.clermont.tax_delinquent`, `oh.hamilton.delinquent_taxes`, `oh.lucas.forfeited_land_sale`, `oh.mahoning.delinquent_taxes`, `oh.medina.delinquent_taxes` | — | 4 | parcel_on_lien |
| `OH-COUNTIES` | `oh.cuyahoga.delinquent_taxes`, `oh.cuyahoga.forfeited_land_sale`, `oh.franklin.tax_lien_sale`, `oh.franklin.delinquent_taxes`, `oh.greene.delinquent_taxes`, `oh.lorain.delinquent_taxes`, `oh.lorain.forfeited_land_sale`, `oh.stark.delinquent_taxes`, `oh.stark.foreclosures`, `oh.stark.civil_sales` | — | 18 | deeds: `oh.cuyahoga.last_transfer`; record_owners: `oh.franklin.rental_contacts`; parcel_on_lien |
| `OK` | — (owners only; national debts/courts) | — | 3 | — |
| `OR` | — (owners only; national debts/courts) | — | 8 | registries: `or.sos.business` |
| `PA` | `pa.berks.upset_sale_unsold`, `pa.cumberland.tax_sales`, `pa.dli.bllc_noncompliance`, `pa.dli.bwc_noncompliance`, `pa.dli.uc_liens`, `pa.montgomery.judicial_sale`, `pa.montgomery.upset_sale`, `pa.philadelphia.li_fines`, `pa.philadelphia.tax_delinquencies`, `pa.washington.judicial_sales`, `pa.washington.repository_sales`, `pa.washington.sheriff_sales`, `pa.washington.upset_sales`, `pa.west_chester.upset_sale` | — | 13 | deeds: `pa.philadelphia.rtt`; mortgages: `pa.philadelphia.rtt`; record_owners: `pa.philadelphia.permits`, `pa.philadelphia.violations`, `pa.philadelphia.appeals`, `pa.philadelphia.clean_seal`, `pa.philadelphia.demolitions`; parcel_on_lien; street_town |
| `PA-ALLEGHENY` | `pa.allegheny.delinquent_real_estate_taxes`, `pa.allegheny.foreclosures`, `pa.allegheny.tax_liens`, `pa.pittsburgh.tax_delinquency`, `pa.pittsburgh.treasury_sales` | — | 2 | registries: `pa.dos.business`; record_owners: `pa.pittsburgh.pli_permits`, `pa.pittsburgh.condemned_properties`; parcel_on_lien |
| `PA-WASHINGTON` | `pa.washington.sheriff_sales` | — | 1 | parcel_on_lien |
| `SC` | `sc.horry.delinquent_tax_sale`, `sc.york.tax_sale`, `sc.beaufort.delinquent_taxes` | — | 13 | parcel_on_lien |
| `SD` | `sd.dor.top_delinquent_business` | — | 6 | — |
| `TN` | — (owners only; national debts/courts) | — | 6 | deeds: `tn.rutherford.last_sale` |
| `TX-COUNTIES` | `tx.tabc.credit_law_delinquent` | — | 5 | record_owners: `tx.collin.cad_building_permits` |
| `TX-DALLAS` | `tx.dallas.tax_roll_delinquent` | — | 1 | parcel_on_lien |
| `TX-HARRIS` | `tx.harris.tax_judgments`, `tx.tceq.civil_judgments`, `tx.tceq.administrative_orders`, `tx.harris.delinquent_taxes` | `tx.harris.jp.civil_judgments`, `tx.harris.district.civil_judgments` | 1 | parcel_on_lien |
| `TX-TARRANT` | `tx.tarrant.tax_roll_delinquent` | — | 1 | — |
| `TX-TRAVIS` | `tx.travis.tax_delinquent` | — | 1 | — |
| `UT` | `ut.box_elder.tax_sale` | — | 2 | parcel_on_lien |
| `VA-COUNTIES` | `va.fauquier.delinquent_taxes` | — | 21 | deeds: `va.norfolk.property_transfers`; record_owners: `va.lynchburg.building_permits`, `va.lynchburg.code_violations`; parcel_on_lien |
| `VA-RICHMOND` | `va.richmond.tax_delinquent` | — | 1 | parcel_on_lien |
| `VT` | `vt.tax.top100_individuals`, `vt.tax.top100_businesses` | — | 1 | deeds: `vt.tax.property_transfers`, `vt.tax.property_transfers_archive`; street_town |
| `WA` | — (owners only; national debts/courts) | — | 7 | — |
| `WI-MILWAUKEE` | `wi.milwaukee.delinquent_taxes`, `wi.milwaukee.foreclosure_sales` | — | 1 | parcel_on_lien |
| `WV` | `wv.bluefield.tax_delinquent` | — | 1 | — |
| `WY` | — (owners only; national debts/courts) | — | 1 | — |
### Inferences
- The fastest coverage wins are wiring: an `HI` run (statewide parcels + `hi.honolulu.owners`) and an `RI` run (`ri.statewide.parcels`, `ri.providence.parcels`, `ri.sos.business`), an `NJ` statewide run that reads the 16 county sheriff-sale lists, and adding the orphaned debt lists (e.g., `wv.statewide.delinquent` to `WV`, `or.sos.ucc` to `OR`, `de.*.sheriff_sales` to `DE`, Louisville lists to `KY`, `va.norfolk.tax_delinquent`/`va.virginia_beach.delinquent_taxes` to VA).
- `docs/gaps.md`'s run column groups runs by two-letter prefix, so a state "has a run" even when it covers one county (MS, NJ, WI).

### Gaps
- Run quality (match counts, last successful run) was not read; `missing_sources()` depends on the local lake and was not executed.

## What do docs/gaps.md and the source docs list as blocked or waiting, and why?

### Takeaway
`docs/gaps.md` itself is a generated presence/absence table (no "blocked" column): it shows 16 states with no debt list, only FL/TX with court judgments, 6 with deed/mortgage instruments and 8 with business registries. The *reasons* live in `config/coverage_notes.yaml`, `config/courts.yaml`, `docs/sources/gap-states.md`, `docs/sources/blocked-alternatives.md` and `reports/Legal reads needed.md`; they fall into robots.txt disallows, bot protection (Cloudflare/Akamai/Imperva/DataDome/F5), proxy blocks in this environment, logins/shared credentials, paid products, records-request-only data, legal reads, and owner decisions.

### Cited Findings
- `docs/gaps.md` per-state debts-by-kind "—" (no debt list): AL, AR, HI, ID, MA, ME, MT, ND, NH, NM, NV, OK, RI, TN, WA, WY; deeds/mortgages present only in FL (Hernando/Hillsborough/Putnam OR), IL (Cook recorder sets, PTAX, Cook sales), IN (SDF), MD (SDAT transfers), NY (ACRIS), PA (Philadelphia RTT); business registry only CO, CT, DC, IA, NY, OR, PA, RI — [docs/gaps.md](/home/user/equity/docs/gaps.md)
- `gaps.md` counts by `INSTRUMENT_SOURCES` prefixes only, so county deed-sales files (e.g., `oh.franklin.transfers_*`, `mn.minneapolis.property_sales*`, `ct.cama.sales`, `vt.tax.property_transfers*`, `va.norfolk.property_transfers`, `*.last_deed`) do not count as "Deeds / mortgages" — [gaps.py](/home/user/equity/src/equity/gaps.py)
- Bankruptcy/district RSS off (config/courts.yaml, rechecked 2026-11-27): robots.txt disallows areb, arwb, canb, ilnb, kyeb, mdb, nmb, nyed, ohnd, pamb, scd, txnd, utb, wiwb; wawb's malformed robots read as intent to disallow; txsb answers 404; mob host does not answer; wvnd answered HTTP 500; empty feeds alnd, flnd, gand, gasd, miwb, nceb, nyeb, nywd, pamd, wvsd. Result: no bankruptcy feed at all for AR, MD, NM, UT — [config/courts.yaml](/home/user/equity/config/courts.yaml)
- Parcel owner blockers (coverage_notes): AZ ADWR terms unread; CA counties redact owners; IN IC 5-14-3-3(f); KS Johnson KORA/subscription, Sedgwick no owners, K.S.A. 45-230; KY statewide for agencies only; LA Jefferson no owners, St. Tammany resets; MD geodata.md.gov maintenance; MO St. Louis City robots 500; MT state host robots (ArcGIS Online copy used); NJ Daniel's Law; NM statewide token, Santa Fe robots; NV NRS 250, Clark internal-use copy; OH statewide withholds owners; OK Cleveland/Comanche none; OR Washington/Clackamas only in paid RLIS; RI RIGIS host unreachable; SD Brown/Brookings none; TN owners from agency-use layer, Shelby/Knox token/refused; TX StratMap read from S3 copy (approved 2026-11-18); VA VGIN robots, several counties publish no owners; WA statewide has no owners, King/Pierce/Clark none — [config/coverage_notes.yaml](/home/user/equity/config/coverage_notes.yaml)
- Left out on purpose / held (gap-states 2026-11-18): Maricopa (written authorization; A.R.S. 39-121.03 commercial purpose decided to apply), Yavapai (non-commercial licence), Clark NV (roll sold $2,500 or $7,500/yr), Washoe (internal-use + signature clause), Johnson KS, Oregon Metro and Lane (paid RLIS/RLID), Mat-Su AK (internal use); held: Sedgwick (firewall), Pennington SD (surnames only), Chesapeake/Newport News/Fairfax/Arlington VA, Polk IA (HTML only), Virginia Beach/Greene MO/Bernalillo NM (robots unreachable at the time), St. Charles MO and Minnehaha SD (bot challenge), Shawnee KS (no service). Note: several of these (e.g., `az.maricopa.parcels`, `az.yavapai.parcels`, `nv.washoe.parcels`, `nm.bernalillo.parcels`, `mo.greene.parcels`, `ks.shawnee.parcels`, `sd.minnehaha.parcels`, `sd.pennington.parcels`, `va.virginia_beach_city.parcels`) are now registered, so this doc is partly superseded by the registry — [gap-states.md](/home/user/equity/docs/sources/gap-states.md); [coverage.md](/home/user/equity/docs/coverage.md)
- State delinquent-taxpayer lists held (2026-11-26): MA (POST search form with anti-forgery token), OR (inside Revenue Online), RI (Cloudflare JS challenge), WY (Google Drive robots), WA (no longer published), AR (vendor map app); SD built (`sd.dor.top_delinquent_business`); SC DOR list proxy-blocked here (MyDORWAY) — [gap-states.md](/home/user/equity/docs/sources/gap-states.md); [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)
- Other per-state blocked items (blocked-alternatives 2026-11-25/27): Harris TX clerk foreclosure notices (none); statewide public-notice sites (none); Franklin OH eviction CSVs (robots); Dallas JP evictions (404); MD District Court eviction data (no names); MI EGLE liens (Akamai 403); Iowa DNR UST liens (3 liens, not built); WI DNR liens (not found); NY LT XML (Cloudflare); NJ LFCP (Imperva); OH LFCP (no table); NV NSCB (prose PDFs); TX abstracts (Tarrant, Fort Bend), OH certificates (Franklin), PA prothonotaries, FL clerks (Pinellas, Orange, Duval): needs request; GA GSCCCA: paid; Santa Clara, MD District Court ($2,775), MN bulk, CT bulk civil, IN IOCS: fee/licence; King WA sales (legal read); Broward OR FTP, Pasco (subscription); WI RETR (login); Wake NC (403); Collin TX permits (proxy-blocked); Muncie/Hammond IN tax sales (IC 5-14-3-3(f) owner decision); Mahoning OH county delinquent layer (owner decision, overlaps existing); Baltimore 2025 tax sale (held, no redemption); Douglas CO investor liens (account no. only); Wyandotte KS and Utah County UT tax layers (403/401) — [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)
- Federal adapters "built, waiting on file" (not registered): FAA aircraft, USPTO trademark/patent, ATF FFL, OSHA; DOL WHD registered but "reads saved files (the DOL API needs a key)"; FJC IDB listed with them — [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md); [registry.py comments](/home/user/equity/src/equity/adapters/registry.py)
- Business registries blocked/unavailable: OH, AK, NV, VT, VA, WA, FL (Sunbiz shared SFTP login = legal read), MD, KY, MN, WY, GA, TX, NC, OK, ND, WI, SD, WV, LA, NE, MT, AR, AZ, NJ, CA, DE, MS, ME, TN, MI, IL, NH, IN, MA; HI registry stale (~2016) and deliberately not loaded — [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md); [business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md)
- Owner-decision blockers that affect every state (still true at this commit): `config/sol.yaml` has 358 `null`s (all 51 states' enforceability/lien/renewal fields), `config/scoring.yaml` 12 nulls, `config/rules.yaml` 11 nulls; homestead/exemption amounts not encoded (`config/exemptions_proposed.yaml`, `config/sol_proposed.yaml` are proposals) — [config/sol.yaml](/home/user/equity/config/sol.yaml); [Gaps and deal flow.md](/home/user/equity/reports/Gaps%20and%20deal%20flow.md)
- Use-restriction flags in force on loaded parcel sources (coverage.md "Use restrictions" column): internal_use_only (AK, IL, KS, LA, NE, NV, SC, TN), no_redistribution (AK, AL, AZ, GA, IL, KS, MI, NE, NJ, NV, OH, SC, TN, VA, WA), no_resale (CO, GA, IA, IN, KS, OH, OK, OR, SC, VA), no_mailing_list (ID, KS, MT), no_commercial_name_address_lists (IN, WA), agency_use_stated (TN), planning_research_only (VA) — [docs/coverage.md](/home/user/equity/docs/coverage.md)

### Inferences
- Many "blocked" items are environment-specific (proxy) or time-specific (empty feeds over Thanksgiving, host maintenance) and are worth a recheck; the hard blockers are legal (CA redaction, NJ Daniel's Law, WA RCW 42.56.070, IN IC 5-14-3-3(f), MT MCA 2-6-1017, AZ A.R.S. 39-121.03) and records-request-only judgment indexes.
- `docs/sources/gap-states.md` is stale relative to the registry; the registry plus coverage.md should be treated as authoritative.

### Gaps
- No single file tracks status per blocked item over time; dates vary 2026-11-18 to 2026-11-27.

## What do the config directories say per state?

### Takeaway
Configs are almost entirely state-prefixed lien/parcel/licence YAML. Business registries: 7 configs (CO, CT, IA, NY, OR, PA, RI in `config/business/`) plus DC in code (`dc_business.py`), 5 recorder configs (3 FL counties, NYC ACRIS, Philadelphia RTT), 5 state-court configs (3 FL counties, 2 Harris TX) and 3 federal-court configs exist; `config/sources.yaml` only holds WV politeness/valid-time parameters.

### Cited Findings
- Config file counts per state (files per directory; "·" = none). `counties` = county parcel layers, `states` = statewide parcel layers (WV statewide is code, TX statewide is `bulk/tx.stratmap.yaml`) — [config/](/home/user/equity/config)

| St | states | counties | liens | deeds | recorders | socrata_parcels | bulk | business | licenses | person_lists | courts_state | courts_federal | zoning |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AK | · | 5 | 2 | · | · | · | · | · | · | · | · | · | · |
| AL | · | 16 | 3 | · | · | · | · | · | · | · | · | · | · |
| AR | 1 | 1 | · | · | · | · | · | · | · | · | · | · | · |
| AZ | · | 15 | 16 | · | · | · | · | · | · | · | · | · | · |
| CA | · | 4 | 25 | 3 | · | 1 | · | · | 4 | 2 | · | · | 1 |
| CO | 1 | · | 10 | 2 | · | · | · | 1 | 7 | · | · | · | · |
| CT | 1 | · | 1 | 1 | · | · | · | 1 | 2 | · | · | · | · |
| DC | 1 | · | 4 | · | · | · | · | · | · | · | · | · | · |
| DE | 1 | 3 | 4 | · | · | · | · | · | 7 | · | · | · | · |
| FL | 1 | · | 14 | 1 | 3 | · | · | · | 9 | · | 3 | · | · |
| GA | · | 14 | 7 | · | · | · | · | · | · | · | · | · | · |
| HI | 1 | · | · | 1 | · | · | · | · | · | · | · | · | · |
| IA | · | 8 | 1 | · | · | · | · | 1 | · | · | · | · | · |
| ID | 1 | · | · | · | · | · | · | · | · | · | · | · | · |
| IL | · | 9 | 18 | 1 | · | · | 1 | · | 8 | 1 | · | · | · |
| IN | 1 | 3 | 5 | · | · | · | · | · | · | 1 | · | · | · |
| KS | · | 4 | 2 | · | · | · | · | · | · | · | · | · | · |
| KY | · | 4 | 3 | · | · | · | · | · | · | · | · | · | · |
| LA | · | 7 | 6 | · | · | · | · | · | 6 | · | · | · | · |
| MA | 1 | · | · | 1 | · | · | · | · | · | 1 | · | · | · |
| MD | 1 | 8 | 9 | 1 | · | · | · | · | 4 | · | · | · | 1 |
| ME | 1 | · | · | · | · | · | · | · | · | · | · | · | · |
| MI | · | 12 | 19 | · | · | · | · | · | · | · | · | · | · |
| MN | 2 | · | 9 | 6 | · | · | · | · | 1 | 1 | · | · | · |
| MO | · | 5 | 3 | 3 | · | · | · | · | 6 | 2 | · | · | · |
| MS | 1 | · | 2 | · | · | · | · | · | · | · | · | · | · |
| MT | 1 | · | · | · | · | · | · | · | · | · | · | · | · |
| NC | 1 | · | 6 | · | · | · | · | · | · | 1 | · | · | · |
| ND | 1 | · | · | · | · | · | · | · | · | · | · | · | · |
| NE | 1 | 5 | 2 | 1 | · | · | · | · | · | · | · | · | · |
| NH | 1 | 1 | · | · | · | · | · | · | · | · | · | · | 1 |
| NJ | 1 | 1 | 18 | · | · | · | · | · | · | 1 | · | · | · |
| NM | · | 5 | 2 | · | · | · | · | · | · | · | · | · | · |
| NV | · | 3 | 7 | 1 | · | · | · | · | · | · | · | · | · |
| NY | 1 | · | 19 | 3 | 1 | 2 | · | 1 | 34 | 2 | · | · | · |
| OH | 1 | 18 | 28 | 10 | · | · | · | · | · | 3 | · | · | · |
| OK | · | 3 | 1 | · | · | · | · | · | · | 2 | · | · | · |
| OR | · | 9 | 2 | 1 | · | · | · | 1 | 5 | · | · | · | · |
| PA | · | 14 | 31 | · | 1 | · | · | 1 | 3 | · | · | · | · |
| RI | 1 | · | · | · | · | · | · | 1 | · | 1 | · | · | 1 |
| SC | · | 13 | 5 | · | · | · | · | · | 1 | · | · | · | · |
| SD | · | 6 | 1 | · | · | · | · | · | · | · | · | · | · |
| TN | 2 | 5 | 4 | · | · | · | · | · | · | · | · | · | · |
| TX | · | 3 | 11 | · | · | 2 | 1 | · | 16 | 2 | 2 | · | · |
| UT | 2 | 2 | 1 | · | · | · | · | · | · | · | · | · | · |
| VA | · | 22 | 13 | 1 | · | · | · | · | 3 | · | · | · | · |
| VT | 1 | · | 2 | 1 | · | · | · | · | 1 | · | · | · | 1 |
| WA | 1 | 7 | 7 | 2 | · | · | · | · | 11 | 1 | · | · | 1 |
| WI | 1 | · | 2 | · | · | · | · | · | · | 1 | · | · | · |
| WV | · | · | 1 | · | · | · | · | · | · | · | · | · | · |
| WY | 1 | · | · | · | · | · | · | · | · | · | · | · | · |
| US | · | · | · | · | · | · | · | · | · | · | · | 3 | · |

- `config/sources.yaml`: only per-source conventions for WV (`wv.statewide.parcels`, `wv.monongalia.assessor.arcgis`, `wv.statewide.delinquent`, `wv.monongalia.assessor.parcelweb`): politeness intervals and a `TODO(Brandon)` on whether tax-year values take effect Jan 1 or the prior July 1 — [config/sources.yaml](/home/user/equity/config/sources.yaml)
- `config/coverage_notes.yaml`: per-state reasons for parcel gaps for AK, AR, AZ, CA, IA, IN, KS, KY, LA, MD, MO, MT, NJ, NM, NV, OH, OK, OR, RI, SD, TN, TX, VA, WA (quoted per state in the matrix) — [config/coverage_notes.yaml](/home/user/equity/config/coverage_notes.yaml)
- `config/recorders/`: `fl.hernando.or`, `fl.hillsborough.or`, `fl.putnam.or` (judgments `JUD/CCJ`, mortgages, satisfactions/releases, `LN` statutory incl. mechanic's, `LNCORPTX` state tax, `LP` lis pendens, `FIN` fixture filings), `ny.nyc.acris` (deeds, mortgages, satisfactions, federal liens, `LOCC` condo liens, `JUDG` as COURT_ORDER because NY money judgments are docketed with County Clerks under CPLR 5018), `pa.philadelphia.rtt` — [config/recorders/](/home/user/equity/config/recorders)
- `config/courts_state/`: `fl.citrus.civil`, `fl.hernando.civil`, `fl.hillsborough.civil`, `tx.harris.district.civil_judgments`, `tx.harris.jp.civil_judgments`; `config/courts_federal/`: `us.epa.echo.judicial_cases`, `us.fjc.idb.civil_judgments`, `us.fjc.idb.direct.civil_judgments` — [config/courts_state/](/home/user/equity/config/courts_state); [config/courts_federal/](/home/user/equity/config/courts_federal)
- `config/socrata_parcels/`: `ca.san_jose.parcels`, `ny.local_rolls.parcels`, `ny.nyc.parcels`, `tx.collin.parcels`, `tx.dallas_city.parcels`; `config/bulk/`: `il.cook.parcels`, `tx.stratmap` (statewide TX from TxGIO public S3) — [config/socrata_parcels/](/home/user/equity/config/socrata_parcels); [config/bulk/](/home/user/equity/config/bulk)
- `config/person_lists/` (22): unclaimed property/uncashed checks (`ca.orange_county`, `ca.sco`, `ma.framingham`, `mo.treasurer`, `nc.raleigh`, `nj.treasury`, `oh.commerce`, `ok.treasurer` x2, `ri.providence`, `tx.college_station`, `tx.comptroller`, `wi.madison`), rental/owner-contact registries (`il.chicago.foreclosed_rental_owners`, `in.bloomington`, `mn.minneapolis`, `ny.nyc.hpd_registration_contacts`, `oh.cincinnati`, `oh.cleveland`, `wa.seattle`), `mo.kansas_city.llc_affidavits` (LLC member affidavits), `ny.dec.charter_boat_licenses` — [config/person_lists/](/home/user/equity/config/person_lists)
- `config/licenses/` (128) concentrated in NY 34, TX 16, WA 11, FL 9, IL 8, CO 7, DE 7, LA 6, MO 6, OR 5, CA 4, MD 4; none in 33 states — [config/licenses/](/home/user/equity/config/licenses)
- `config/courts.yaml`: 104 enabled RSS court ids; mapped-but-off ids listed per state in the matrix — [config/courts.yaml](/home/user/equity/config/courts.yaml)
- `config/states/` holds statewide parcel configs for AR, CO, CT, DC, DE, FL, HI, ID, IN, MA, MD, ME, MN (+`mn_metro`), MS, MT, NC, ND, NE, NH, NJ, NY, OH, RI, TN (+`tn_owners`), UT (+`ut_lir`), VT, WA, WI, WY — [config/states/](/home/user/equity/config/states)

### Inferences
- States with zero non-parcel configs (only a parcel layer + federal RSS): ID, ME, MT, ND, WY (and AR, which also has no bankruptcy feed). These are the emptiest jurisdictions in the repo.

### Gaps
- `config/zoning/local_layers.json` (local zoning per state) was not broken out here; `docs/gaps.md` gives counts per state.

## Which federal/national sources are loaded, and how are they used?

### Takeaway
About 40 national adapters are registered. Only five feed every match run as debts or judgments (FJC IDB x2, EPA ECHO judicial cases, SBA 7(a)/504 charge-offs, SBA PPP charge-offs); 13 more are optional people-behind-business registries (NPPES, FMCSA, FCC ULS x5, IRS 990 officers, SEC Form D/insiders/IAPD, MSHA mines, LDA registrants). FAA aircraft, USPTO, ATF FFL and OSHA adapters are written but not registered (waiting on a hand-saved file); the FJC *bankruptcy* IDB and CourtListener backfill are not built.

### Cited Findings
- Registered national sources (local-lake build status in brackets; "run" = read by every match run): `us.fjc.idb.civil_judgments` [built, run], `us.fjc.idb.direct.civil_judgments` [built, run], `us.epa.echo.judicial_cases` [built, run], `us.sba.chargeoffs` [built, run], `us.sba.ppp_chargeoffs` [built, run], `us.hud.fha_reo` [built], `us.federalregister.realty_notices` [built], `us.federalregister.loan_sales` [not built locally], `us.fhfa.hpi_zip5`, `us.fhfa.hpi_tract`, `us.sba.ppp_loans`, `us.sba.7a_504_loans`, `us.usaspending.recipients`, `us.irs.eo_bmf` (EIN), `us.irs.990_officers` (EIN + officers; optional registry), `us.sec.form_d`, `us.sec.insiders`, `us.sec.iapd_advisers`, `us.sec.submissions` (CIK, former names), `us.cms.nppes` (NPI, phones; optional registry), `us.cms.open_payments`, `us.cms.opt_out_affidavits`, `us.cms.revoked_providers`, `us.hhs_oig.leie`, `us.fmcsa.carrier_census` (USDOT, officers, phones; optional registry), `us.dol.whd_cases` (reads saved files), `us.dol.msha_mines`, `us.dol.msha_assessed_penalties` (debt kind administrative_order), `us.treasury.ofac_sdn`, `us.treasury.ofac_consolidated`, `us.fdic.institutions`, `us.fdic.locations`, `us.ncua.credit_unions`, `us.senate.lda_registrants`/`_clients`/`_lobbyists`, `us.fda.drug_establishments`, `us.eia.form860`, `us.fcc.uls_amateur`/`_gmrs`/`_land_mobile_private`/`_land_mobile_commercial`/`_land_mobile_broadcast` (FRN), `us.local.zoning`; plus 104 court RSS adapters `us.<court>.rss` (bankruptcy and district) — [registry.py](/home/user/equity/src/equity/adapters/registry.py); [resolve.py](/home/user/equity/src/equity/matching/resolve.py)
- `docs/gaps.md` states the national sources "FJC civil judgments, EPA judicial cases, SBA charge-offs, HUD REO, Federal Register notices ... are read by every match run; they are not counted per state" (note: HUD REO and Federal Register are not in `FEDERAL_COURTS`/`FEDERAL_DEBTS`, so this sentence is broader than the code) — [docs/gaps.md](/home/user/equity/docs/gaps.md); [resolve.py](/home/user/equity/src/equity/matching/resolve.py)
- Written but not registered: `us.faa.aircraft_registry`, `us.uspto.trademark_owners`, `us.uspto.patent_assignments`, `us.atf.ffl`, `us.dol.osha_penalties` ("joins once a hand-saved fixture exists"; "Each official channel needs a key or sits behind Akamai / AWS WAF / robots") — [registry.py](/home/user/equity/src/equity/adapters/registry.py); [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)
- Not built / held nationally: FJC bankruptcy IDB (`cpbank18on.zip`; no code references found in `src/` or `config/`), CourtListener bulk dockets (licence unresolved CC BY-ND vs PDM), GLEIF golden copy (CC0 confirmed; "next step"), GSA Auctions (api.data.gov key), FEC contributions (commercial-use ban: do not build), ProPublica 990s (resale ban; IRS XML used instead), USCG vessels (individual owners removed 2017), HMDA/PMMS (no names), BOEM leases (company names only), Kroll/Epiq/Stretto claims registers (robots/403), PACER (metered; guard only) — [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md); [Data source gap analysis.md](/home/user/equity/reports/Data%20source%20gap%20analysis.md)
- Identifier joins use EIN, NPI, CIK, FRN, USDOT, licence numbers, parcel ids, phone and email; phone-based matches are emitted as `review`, not `auto` — [graph.py](/home/user/equity/src/equity/matching/graph.py); commit `7b380e9`

### Inferences
- National debt coverage for every state rests on SBA charge-offs and federal civil judgments (FJC copy stops at filings through 2022-03-31 per the judgment report), so states without local lists get very few debt leads.
- A state-level bankruptcy screen exists for 47 jurisdictions via RSS only (last ~24 hours per poll); AR, MD, NM, UT have none and no historical backfill exists.

### Gaps
- Whether the hosted lake has built the many national registries marked not built locally is unknown from local files.

## What do reports/*.md and research_notes/ already identify as missing per state?

### Takeaway
The reports agree that free bulk private money judgments do not exist outside NY (government creditors), Harris County TX and three Florida counties; that recorder indexes are obtainable mainly by records request (best odds FL, NY, TX, GA, MD; dead ends WA, AZ, ME, AL, AR, TN, DE, KY, VA, IN); that voter files are lawful for this use in only 16 jurisdictions; and that most remaining gaps are owner decisions (SOL/scoring nulls, legal reads) rather than data access. Several report statements are now stale relative to the registry.

### Cited Findings
- Private judgments: "No state publishes private civil money judgments in free bulk"; TX abstracts, OH certificates (ORC 2329.02), PA prothonotaries, FL clerks need records requests; GSCCCA (GA) paid; the highest-value blocked host was Harris County JP extracts (since built as `tx.harris.jp.civil_judgments`) — [Data source gap analysis.md](/home/user/equity/reports/Data%20source%20gap%20analysis.md); [More free judgment sources.md](/home/user/equity/reports/More%20free%20judgment%20sources.md)
- Judgment-lien mechanics by state (unverified statute table): docket states PA, NJ, NY, NC, WI (court feed suffices); recording states CA, TX, FL, AZ, IL, MI, OH (recorder hit needed); levy states MA, NH, RI — [Data source gap analysis.md](/home/user/equity/reports/Data%20source%20gap%20analysis.md)
- Recorder records-request ranking (normalized 1-5): FL 5, NY 5; TX, GA, MD, NC, WV, IA, ID, CT, NV, WY 4; OH, MA, NJ, MS, MO, OR, NE, DC, HI, RI, SC, KS 3; PA, ND, MN, OK, AK, MI, IL, WI, NH, VT, MT, SD, LA, NM, UT, CA, CO 2; IN, VA, KY, DE, TN, AR, AL, ME, AZ, WA 1 (blockers: residency-only AL, AR, DE, KY, TN, VA; WA commercial-list bar; ME voluntary-only bulk). Every statute flagged as needing counsel; many hosts unreachable so findings rest on search excerpts — [Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)
- Voter files: allowed with no use restriction in AK, AR, CO, DC, FL, MI, MS, NC, OH, WI; allowed with conditions in ID, IN (county only), NJ, RI, SC, TX; the other 35 prohibit the use; CT, AL, OK, UT tightened in 2025-26 — [Voter file access by state.md](/home/user/equity/reports/Voter%20file%20access%20by%20state.md)
- Deal-flow scan (2026-11-25): mortgages/satisfactions loaded in only 5 states, so `equity_est` cannot net senior debt in the other 46; debt lists none in 20 states (now 16 per regenerated gaps.md: IA, KY, OR, SD gained lists); private judgments only TX and FL; business registries 8; "Owner names: only HI is missing statewide"; deceased/change-of-address: no free compliant source (SSA DMF restricted, LADMF paid, NCOA licensed) — [Gaps and deal flow.md](/home/user/equity/reports/Gaps%20and%20deal%20flow.md)
- Legal reads pending: King WA sales file (not loaded), TN Public Use owners (since loaded for internal use), MT owner use, WA and IN commercial name-list statutes, AZ commercial-purpose statement, Genesee MI conveyance clause, Maricopa unsold liens (since registered), FL Sunbiz shared SFTP (not loaded) — [Legal reads needed.md](/home/user/equity/reports/Legal%20reads%20needed.md)
- Stale claims to discount: "MT and NV have none [parcel adapter]" and "12 states have no owner names" (now 51/51 with parcels, only CA/HI/RI without owners per coverage.md); "Three of the 11 registered court RSS feeds now fail" (now 104 RSS adapters); "WV ... has no match run" (now `WV`); "SBA ... Missing", "HUD homes Missing", "FAA ... Missing" (SBA/HUD now registered; FAA written, unregistered) — [Data source gap analysis.md](/home/user/equity/reports/Data%20source%20gap%20analysis.md) vs [docs/coverage.md](/home/user/equity/docs/coverage.md) and [registry.py](/home/user/equity/src/equity/adapters/registry.py)
- Research notes folders covering these questions: `research_notes/Data source gap analysis/` (courts, entities_money, government_sales, property_land, software_features, wealth_assets), `research_notes/Recorder data records laws by state/` (six regions), `research_notes/More free judgment sources/` (arcgis_socrata_sweep, city_county_open_data, federal_sources, reachable_portals_sweep, recorders_nonprofit_foia, state_agency_lists), `research_notes/Republished court judgment datasets/`, `research_notes/Voter file access by state/`, `research_notes/Judgment equity data and tasks/` — [research_notes/](/home/user/equity/research_notes)

### Inferences
- Per-state priorities implied by the repo state: (1) wire orphaned lists and add HI/RI/NJ-statewide runs; (2) records-request pilot where law is favorable and the repo has thin debt data (GA, MD, NC, WV, IA, ID, CT, NV, WY); (3) owner-name fills remain legally capped in CA, NJ, WA, IN, MT.

### Gaps
- The regional research_notes files were not re-read line by line here (the synthesized reports were used); per-county details in them may add sources not reflected in this matrix.
- No report was found that inventories HOA, mechanics or child-support liens per state; their absence in the repo is a finding, not a researched conclusion that free sources do not exist.
