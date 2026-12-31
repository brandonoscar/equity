# Site terms check, share 4 of 5 (2026-12-28)

Rows of `docs/unchecked_sites_dec28.csv` (branch `claude/unchecked-sites-dec28`) whose `share` is 4:
42 sites, of which 41 were checked and 1 is marked "leave alone". The 106 unclear sources on the
terms page are not part of this share.

**Result:** 10 allowed, 7 barred, 24 unclear (two of the unclear sites are mostly allowed: one
ArcGIS host with 137 of 138 layers allowed, and one S3 host with 1 of 2 sources allowed).

| Verdict | Sites |
|---|---|
| allowed | 4, 9, 14, 19 (WV recorder indexes), 24, 149, 154, 164, 174 (WV sheriff tax sites), 194 (services9.arcgis.com, 62 layers) |
| barred | 29, 34, 159, 169, 179, 199, 204: robots.txt gave no answer, which the project rule counts as disallow (34 and 179 only because this machine cannot reach their ports) |
| unclear | 39 to 139 (21 federal court RSS feeds, one PACER sentence), 144 (Iron UT layer licence unreadable), 184 (NC voter file), 189 (Umatilla OR, one layer) |

## How it was checked

- One request at a time per site, at least 2 seconds apart, user agent
  `equity-records/0.1 (public records research; respects robots.txt)`, TLS always verified. No
  CAPTCHA, login, form post or accepted terms. Nothing was paused, deleted or changed.
- A first agent read robots.txt and the terms and saved the pages. A second agent judged the saved
  pages without seeing the first verdict and without fetching anything.
- **Agreement: 41 of 41 sites and all 241 sources got the same verdict from both readers** (39 was judged barred by both on the first, silent reading and moved to unclear after the retry). The
  only difference is how site 189 is summed up (first reader "unclear" because one layer differs,
  second "allowed" for the site); per source both say 137 allowed, `or.umatilla.parcels` unclear.
- Project rule used: robots.txt 5xx or no answer = disallow; 404 = no file = allowed. Both readers
  also read the 403 "Invalid URL" and S3 "AccessDenied" answers of shared hosts as no file. The rule
  does not name 403; if 403 should count as no answer, sites 184, 189 and 194 become barred.

## By site

| # | Site | Sources | Verdict | robots.txt | Deciding sentence | Page |
|---|---|---|---|---|---|---|
| 4 | `129.71.117.225` | `wv.marshall.recorder_index` | allowed | no file (HTTP/1.1 404 Not Found) |  | http://129.71.117.225/Default.aspx |
| 9 | `129.71.118.43` | `wv.doddridge.recorder_index` | allowed | no file (HTTP/1.1 404 Not Found) |  | http://129.71.118.43/Default.aspx |
| 14 | `129.71.205.30` | `wv.roane.recorder_index` | allowed | no file (HTTP/1.1 404 Not Found) |  | http://129.71.205.30/Default.aspx |
| 19 | `45.52.192.171` | `wv.mason.recorder_index` | allowed | no file (HTTP/1.1 404 Not Found) |  | http://45.52.192.171/Default.aspx |
| 24 | `boone.softwaresystems.com` | `wv.boone.delinquent_taxes` | allowed | no file (404) | THE BOONE COUNTY SHERIFF DISCLAIMS ANY LIABILITY AND/OR LOSS ARISING FROM THE USE OF AND/OR RELIANCE UPON SAID INFORMATION. | http://boone.softwaresystems.com/index.html |
| 29 | `caselook.lebanonohio.gov` | `oh.lebanon.municipal_civil_judgments` | barred | no answer (curl 35: connection reset by peer, TLS handshake) |  | https://caselook.lebanonohio.gov/robots.txt |
| 34 | `documentsearch.payettecounty.org:444` | `id.payette.recorder_index` | barred | no answer (curl 35: connection reset; this session's agent proxy cannot tunnel non-443 HTTPS ports) |  |  |
| 39 | `ecf.alnb.uscourts.gov` | `us.alnb.rss` | unclear | no file (404 on a second try at 22:51 UTC; the first try got an empty reply) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 44 | `ecf.cacd.uscourts.gov` | `us.cacd.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 49 | `ecf.casd.uscourts.gov` | `us.casd.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 54 | `ecf.flmb.uscourts.gov` | `us.flmb.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 59 | `ecf.gamb.uscourts.gov` | `us.gamb.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 64 | `ecf.ianb.uscourts.gov` | `us.ianb.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 69 | `ecf.innb.uscourts.gov` | `us.innb.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 74 | `ecf.kywb.uscourts.gov` | `us.kywb.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 79 | `ecf.lawb.uscourts.gov` | `us.lawb.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 84 | `ecf.mied.uscourts.gov` | `us.mied.rss` | unclear | no file (HTTP/1.0 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 89 | `ecf.msnb.uscourts.gov` | `us.msnb.rss` | unclear | no file (HTTP/1.1 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 94 | `ecf.ncmd.uscourts.gov` | `us.ncmd.rss` | unclear | no file (HTTP/1.1 404 Not Found) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 99 | `ecf.nhb.uscourts.gov` | `us.nhb.rss` | unclear | allows (200) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 104 | `ecf.nynd.uscourts.gov` | `us.nynd.rss` | unclear | no file (404) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 109 | `ecf.ohsb.uscourts.gov` | `us.ohsb.rss` | unclear | no file (404) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 114 | `ecf.orb.uscourts.gov` | `us.orb.rss` | unclear | no file (404) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 119 | `ecf.rib.uscourts.gov` | `us.rib.rss` | unclear | no file (404) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 124 | `ecf.tnwb.uscourts.gov` | `us.tnwb.rss` | unclear | allows (200) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 129 | `ecf.txwb.uscourts.gov` | `us.txwb.rss` | unclear | no file (404) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 134 | `ecf.waeb.uscourts.gov` | `us.waeb.rss` | unclear | no file (404) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 139 | `ecf.wyb.uscourts.gov` | `us.wyb.rss` | unclear | no file (404) | Misuse includes, but is not limited to, using an automated process to repeatedly access those portions of the PACER application that do not assess a fee (i.e., calendar events report or case header information) for purposes of collecting case information. | https://pacer.uscourts.gov/policy-procedures |
| 144 | `gis.ironcounty.net` | `ut.iron.delinquent_taxes` | unclear | no file (404) |  | https://gis.ironcounty.net/server/rest/services/Plat_Map/Gradient_Parcels/MapServer/44?f=json |
| 149 | `hancock.softwaresystems.com` | `wv.hancock.delinquent_taxes` | allowed | no file (404) |  | http://hancock.softwaresystems.com/index.html |
| 154 | `kanawha.softwaresystems.com` | `wv.kanawha.delinquent_taxes` | allowed | no file (404) |  | http://kanawha.softwaresystems.com/index.html |
| 159 | `manchestertwp.com` | `nj.manchester.tax_sale` | barred | no answer (curl 35: connection reset by peer, TLS handshake) |  | https://manchestertwp.com/robots.txt |
| 164 | `mcdowell.softwaresystems.com` | `wv.mcdowell.delinquent_taxes` | allowed | no file (404) |  | http://mcdowell.softwaresystems.com/index.html |
| 169 | `monroe.softwaresystems.com` | `wv.monroe.delinquent_taxes` | barred | no answer (503) |  | http://monroe.softwaresystems.com/robots.txt |
| 174 | `pendleton.softwaresystems.com` | `wv.pendleton.delinquent_taxes` | allowed | no file (404) |  | http://pendleton.softwaresystems.com/index.html |
| 179 | `recorder.humboldtcountynv.gov:8443` | `nv.humboldt.recorder_index` | barred | no answer (curl 35: connection reset; this session's agent proxy cannot tunnel non-443 HTTPS ports) |  |  |
| 184 | `s3.amazonaws.com` | `nc.sbe.voter_file`, `tx.statewide.parcels` | 1 allowed, 1 unclear | no file (HTTP 403 (S3 AccessDenied XML, no robots file served)) | Unless otherwise noted on an individual document, the State of North Carolina grants permission to copy and distribute non-image files, documents, and information for non-commercial use, provided they are copied and distributed without alteration and appropriately cite to the source. | https://www.nc.gov/disclaimer-terms-use |
| 189 | `services3.arcgis.com` | 138 sources (listed below) | allowed, 1 unclear | no file (403) | For non governmental agencies, the cost to purchase the taxlot data is $500-530. | https://services3.arcgis.com/tNPgIZWOB0Efvm0g/arcgis/rest/services/Tax_Lots/FeatureServer/0?f=json |
| 194 | `services9.arcgis.com` | 62 sources (listed below) | allowed | no file (403 (body: "Invalid URL")) |  |  |
| 199 | `waynecountyclerk.co.wayne.ny.us` | `ny.wayne.recorder_index` | barred | no answer (curl 60: unable to get local issuer certificate) |  | https://waynecountyclerk.co.wayne.ny.us/robots.txt |
| 204 | `www.craigheadcountyar.gov` | `ar.craighead.delinquent_personal_property`, `ar.craighead.delinquent_real_estate` | barred | no answer (curl 60: unable to get local issuer certificate) |  | https://www.craigheadcountyar.gov/robots.txt |
| 209 | `www.utahcounty.gov` | `ut.utah.recorder_index` | not checked | | | Marked "leave alone" in the shared list |

Date of every reading: 2026-12-28.

## Open questions for the owner

1. **Federal court RSS feeds (21 sites, `us.*.rss`).** robots.txt allows each of these feeds. PACER's
   Policy & Procedures (https://pacer.uscourts.gov/policy-procedures) says: "Misuse includes, but is
   not limited to, using an automated process to repeatedly access those portions of the PACER
   application that do not assess a fee (i.e., calendar events report or case header information)
   for purposes of collecting case information." PACER's FAQ offers the feeds free to subscribers.
   Whether that clause, written for account holders, covers the public `rss_outside.pl` feed is a
   person's call.
2. **NC voter file (`nc.sbe.voter_file`).** The nc.gov terms linked from the NCSBE page grant
   copying "for non-commercial use"; the bucket ReadMe calls the data public information under G.S.
   132-1 and 163-82.10 and states no use limit. The adapter's own terms note mentions the footer
   link but not the non-commercial wording.
3. **Umatilla OR parcels (`or.umatilla.parcels`).** The layer says: "For non governmental agencies,
   the cost to purchase the taxlot data is $500-530." It does not bar the free service.
4. **403 from shared hosts.** Should a 403 to robots.txt count as no file (as read here) or as no
   answer?
   **Decided 2026-12-31 (owner): a 403 on robots.txt from these three hosts (sites 184, 189 and
   194) does not pause a source.** Their 202 sources stay on and are read as before.

## Rechecks needed (not a site's own answer)

A second robots.txt request at 22:51 to 22:52 UTC: 39 answered (404, now unclear like the other courts); 29, 159, 199 and 204 still gave no answer and 169 again answered 503.


- 34 (Payette ID, port 444) and 179 (Humboldt NV, port 8443): this machine's proxy cannot open
  HTTPS on ports other than 443, so the request never reached the county. Recheck from a machine
  that can.
- 199 (Wayne NY) and 204 (Craighead AR): the certificate chain could not be verified, likely an
  incomplete chain on the server. Verification was not bypassed.
- 169 (Monroe WV): 503 with an upstream connection timeout; likely transient.
- 144 (Iron UT): robots.txt now answers 404, but the layer metadata reset twice.
- 4, 9, 14, 19 (WV IDX Search): the pages' About/Information popups load only by a form post,
  which the rules don't allow, so they were not read.

## Sources on the two ArcGIS hosts

- 189 `services3.arcgis.com`, all allowed except `or.umatilla.parcels` (unclear): `ak.dillingham.parcels`, `ak.haines.parcels`, `az.tucson.code_cases`, `az.tucson.code_liens`, `ca.anaheim.business_licenses`, `ca.del_norte.parcels`, `ca.siskiyou.parcels`, `co.adams.property_sales`, `co.el_paso.code_violations`, `ct.statewide.parcels`, `ga.brantley.parcels`, `ga.camden.parcels`, `ga.candler.parcels`, `ga.gwinnett.parcels`, `ga.lowndes.parcels`, `hi.maui.owners`, `hi.maui.parcels`, `ia.monroe.parcels`, `ia.monroe.tax_sale`, `id.bonner.parcels`, `id.twin_falls.parcels`, `il.adams.parcels`, `il.clinton.parcels`, `il.cumberland.delinquent_taxes`, `il.cumberland.parcels`, `il.decatur.code_cases`, `il.douglas.parcels`, `il.jasper.last_sale`, `il.lake.parcels`, `il.morgan.parcels`, `il.wayne.last_sale`, `in.hammond.tax_sale_2027`, `in.kosciusko.tax_sale_2026`, `ks.atchison.last_sale`, `ks.linn.tax_sale`, `ky.kgs.wells`, `la.acadia.last_sale`, `la.acadia.parcels`, `la.shreveport.adjudicated_property`, `me.camden.parcels`, `mi.ingham.parcels`, `mi.kalamazoo.delinquent_2024`, `mi.kalamazoo.delinquent_taxes`, `mi.kalamazoo.foreclosed_2022`, `mi.kalamazoo.forfeited_2018`, `mi.kalamazoo.forfeited_2020`, `mi.kalamazoo.forfeited_2023`, `mi.kalamazoo.forfeited_2024`, `mi.kalamazoo.forfeited_parcels`, `mi.roscommon.parcels`, `mi.saginaw.parcels`, `mi.sault_ste_marie.parcels`, `mi.sault_ste_marie.transfers_1`, `mi.sault_ste_marie.transfers_2`, `mi.sault_ste_marie.transfers_3`, `mi.van_buren.parcels`, `mn.swift.parcels`, `mo.callaway.last_sale`, `mo.callaway.parcels`, `mo.jackson.parcels`, `ms.harrison.tax_sale_2026`, `ms.harrison.tax_sale_parcels`, `nc.burke.property_sales`, `nc.swain.last_sale`, `nc.swain.parcels`, `nd.goldenvalley.parcels`, `ne.cass.last_sale`, `ne.cass.parcels`, `ne.hall.parcels`, `nh.durham.parcels`, `nh.north_hampton.parcels`, `nm.chaves.parcels`, `nm.lea.last_sale`, `nm.lea.parcels`, `nm.sandoval.parcels`, `oh.allen.parcels`, `oh.ashtabula.last_sale`, `oh.ashtabula.parcels`, `oh.clark.last_sale`, `oh.clark.parcels`, `oh.cleveland.boardup_permits`, `oh.cleveland.building_permits`, `oh.cleveland.building_violations`, `oh.cleveland.certificates_of_disclosure`, `oh.cleveland.civil_tickets`, `oh.cleveland.condemnations`, `oh.cleveland.demolition_permits`, `oh.cleveland.land_bank`, `oh.cleveland.rental_registrations`, `oh.lawrence.last_sale`, `oh.lawrence.parcels`, `oh.lucas.forfeited_land_sale`, `oh.lucas.land_bank`, `oh.lucas.parcel_sales`, `oh.lucas.parcels`, `oh.miami.delinquent_taxes`, `oh.miami.last_sale`, `oh.miami.parcels`, `oh.noble.delinquent_taxes`, `oh.noble.parcels`, `oh.paulding.last_sale`, `oh.paulding.parcels`, `oh.perry.last_sale`, `oh.perry.parcels`, `oh.summit.parcels`, `ok.wagoner.parcels`, `or.baker.last_sale`, `or.baker.parcels`, `or.gilliam.parcels`, `or.josephine.last_sale`, `or.josephine.parcels`, `or.lake.parcels`, `or.umatilla.parcels`, `pa.huntingdon.last_sale`, `pa.huntingdon.parcels`, `ri.foster.last_sale`, `ri.foster.parcels`, `sc.dillon.last_sale`, `sc.dillon.parcels`, `sc.lancaster.parcels`, `sd.dewey.parcels`, `tn.washington.last_sale`, `tn.washington.parcels`, `tx.bell.eviction_cases`, `va.chesterfield.last_sale`, `va.chesterfield.parcels`, `va.danville_city.last_sale`, `va.danville_city.parcels`, `va.shenandoah.last_sale`, `va.shenandoah.parcels`, `va.wythe.last_sale`, `va.wythe.parcels`, `wa.benton.parcels`, `wa.grays_harbor.parcels`, `wa.skamania.parcels`, `wa.tacoma.code_violations`, `wi.statewide.parcels`, `wy.campbell.parcels`
- 194 `services9.arcgis.com`, all allowed: `ak.nome.parcels`, `al.hale.last_sale`, `al.hale.parcels`, `ca.amador.parcels`, `fl.statewide.parcels`, `ga.dooly.parcels`, `ga.meriwether.parcels`, `ga.morgan.parcels`, `ia.butler.last_sale`, `ia.grundy.parcels`, `il.rock_island.last_sale`, `il.schuyler.delinquent_taxes`, `il.schuyler.last_sale`, `il.schuyler.parcels`, `il.warren.last_sale`, `il.warren.parcels`, `ks.barber.parcels`, `ks.ellsworth.parcels`, `ks.geary.parcels`, `ks.labette.parcels`, `ks.pawnee.parcels`, `ks.russell.parcels`, `me.gray.parcels`, `me.jay.last_sale`, `me.jay.parcels`, `me.naples.parcels`, `mi.bay.last_sale`, `mi.bay.parcels`, `mi.ionia.parcels`, `ne.washington.parcels`, `nh.windham.parcels`, `nm.valencia.tax_auction`, `nv.pershing.parcels`, `nv.whitepine.parcels`, `oh.guernsey.last_sale`, `oh.guernsey.parcels`, `oh.morrow.last_sale`, `oh.morrow.parcels`, `oh.tuscarawas.last_sale`, `oh.tuscarawas.parcels`, `oh.washington.last_sale`, `oh.washington.parcels`, `ok.creek.parcels`, `or.jefferson.parcels`, `pa.west_chester.upset_sale`, `ri.glocester.last_sale`, `ri.glocester.parcels`, `sc.edgefield.last_sale`, `sc.edgefield.parcels`, `sc.greenwood.parcels`, `sc.kershaw.last_sale`, `sc.kershaw.parcels`, `sc.mccormick.last_sale`, `sc.mccormick.parcels`, `sc.williamsburg.last_sale`, `sc.williamsburg.parcels`, `tx.rockwall.last_sale`, `tx.rockwall.parcels`, `va.bristol.last_sale`, `va.franklin_county.last_sale`, `va.franklin_county.parcels`, `va.middlesex.parcels`

The readings are plain-language summaries, not legal advice.
