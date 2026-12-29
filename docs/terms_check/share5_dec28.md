# Site terms check, share 5 of 5 (28 December 2026)

The rows of `docs/unchecked_sites_dec28.csv` (branch `claude/unchecked-sites-dec28`) whose `share`
is 5: 42 sites, the 5th, 10th, 15th ... of the 212 sites that a robots.txt recheck could not read
or did not ask. None of them is marked "leave alone". One of them, `services5.arcgis.com`, is
Esri's shared host behind 96 of our sources, so it was judged source by source: 137 judgments in
all.

**Result: 129 allowed, 1 barred, 7 unclear.** Nothing was paused, changed or deleted. (Before the owner's
2026-12-29 PACER ruling below it stood at 109 allowed, 1 barred, 27 unclear.)

## How it was checked

- For each site: robots.txt (HTTP status and the lines that apply to `*` and to any group naming
  Claude crawlers), the paths the source's config fetches, the site's terms, disclaimer or licence
  pages, and for ArcGIS services the service and layer JSON and the item's `licenseInfo` on
  ArcGIS Online. Each result was compared with the `terms:` note in the source's config.
- Rules: `docs/ops/robots_policy.md` (RFC 9309: 4xx means no rules; 5xx or no connection means the
  loader treats the host as closed) and the owner's rulings in `docs/sources/access-rulings.md`.
  A clause barring automated access, bulk copying, commercial use or reproduction, or a login,
  CAPTCHA or bot challenge, is barred. A clause whose reach is a judgement is unclear.
- Two independent checkers judged every site. The second never saw the first's answers. Where
  they agree, that is the result. Where they differ, the result is **unclear** and both readings
  are given below. They agreed on 133 of 137.
- Plain GETs only, user agent `equity-records (terms check)`, one request at a time per host and at
  least 3 to 5 seconds apart. No login, no CAPTCHA, no form posts, no terms accepted. Checked
  2026-12-28 between 22:40 and 23:20 UTC; the three unreachable sites (Tucker WV, Georgetown SC,
  Dallas TX) were retried about every 30 minutes from 23:17 to 04:28 UTC on 29 December and never answered.

## Barred (1)

- **`tx.harris.tax_judgments`** (`services5.arcgis.com/.../Tax_Delinquent_Parcels/FeatureServer/1`).
  Both checkers: the service and the layer now answer `{"error":{"code":499,"message":"Token
  Required"}}`. The layer is no longer public. The config (checked 2026-11-22) says public, no
  login. The load is probably failing too.

## The federal court RSS feeds: allowed by the owner's ruling (20)

**Owner ruling 2026-12-29 ("Account holders only"):** the PACER misuse sentence binds PACER account
holders, not the public, no-login feed. All 20 are allowed; the ruling is recorded in
`docs/sources/access-rulings.md` and in the adapter's terms note. Both checkers had judged them unclear:

`us.alsb.rss`, `us.caeb.rss`, `us.cob.rss`, `us.flmd.rss`, `us.gamd.rss`, `us.iasb.rss`, `us.innd.rss`,
`us.laeb.rss`, `us.lawd.rss`, `us.miwd.rss`, `us.mssb.rss`, `us.ncwb.rss`, `us.njb.rss`, `us.nysb.rss`,
`us.ohsd.rss`, `us.paeb.rss`, `us.scb.rss`, `us.txeb.rss`, `us.txwd.rss`, `us.wieb.rss`. Each reads only
`https://ecf.<court>.uscourts.gov/cgi-bin/rss_outside.pl` (`src/equity/adapters/federal/ecf_rss.py`).

- robots.txt: 404 on 19 hosts, an empty 200 file on `ecf.wieb`: no rules. Every feed answers 200
  XML with no login and no challenge.
- The deciding sentence, PACER Policies and Procedures (https://pacer.uscourts.gov/policy-procedures):
  *"Misuse includes, but is not limited to, using an automated process to repeatedly access those
  portions of the PACER application that do not assess a fee (i.e., calendar events report or case
  header information) for purposes of collecting case information."* It sits in the acknowledgment
  PACER account holders accept; the feed needs no account. Both checkers: unclear.
- Leaning allowed: Southern Ohio's own page (https://www.ohsd.uscourts.gov/rss-feeds) offers the
  feed "To allow for easier public access to specific data"; Western Texas's CM/ECF page links it
  as "RSS Feed (Last 24 Hours)"; the Southern New York bankruptcy court's notice says the records
  are "capable of being used for any purpose".
- The config note (2026-11-15) reads the PACER terms as barring only "fee-avoiding harvesting of
  PACER itself"; it leaves out the sentence above.
- Seven of these are district courts, not bankruptcy courts (flmd, gamd, innd, lawd, miwd, ohsd,
  txwd); their feeds carry civil and criminal entries too.

## Other unclear (7)

| Source | Why | What would settle it |
|---|---|---|
| `wv.tucker.recorder_index` (`50.21.77.9`) | Unreachable: robots.txt answered 503 (connection timeout at the proxy) on every try, last at 23:17 UTC. The loader treats the host as closed. No terms bar it. | A recheck when the host answers. |
| `sc.georgetown.parcels`, `sc.georgetown.last_sale` (`gis1.georgetowncountysc.org`) | The site's TLS certificate expired 2026-12-12; nothing could be read without disabling verification (not done). The config's note (2026-11-24) records the licence as "personal or internal use only and no copying or reproduction": if that still stands, both are barred. The loads will fail until the certificate is renewed. | Read the licence once the certificate is renewed. |
| `nm.hidalgo.recorder_index` (`records.hidalgocounty.org:8008`) | robots.txt 404 (no rules). Every page past the sign-in sits behind a "Public Login" button, a form post this check may not make, so the disclaimer the config cites was not read. The owner's 2026-12-22 ruling allows free guest sessions where no terms ban automation; nothing seen contradicts it. | Read the disclaimer behind the guest button, as the loader does. |
| `nj.ewing.tax_sale` (`ewingnj.org`) | **Checkers split.** First: the first request got a bot-verification page ("Please wait while your request is being verified..."), which the rules count as barred; the next six requests, the tax-list PDF included, were served. Second: no challenge seen. Both: robots.txt allows `/filelink/` and the site has no terms of use. | The owner's call on a challenge that appears only sometimes. |
| `co.garfield.parcels`, `co.garfield.last_sale` (`maps.garfield-county.com`) | **Checkers split.** robots.txt 404. The item licence says the data is "provided here as a service to the public to be used for general reference only". First: a use-purpose clause, unclear. Second: part of the as-is disclaimer, allowed. | The owner's reading of "general reference only". |
| `in.lake.parcels` (`services5.arcgis.com`) | **Checkers split.** The item licence (https://www.arcgis.com/home/item.html?id=18b6b08c8c7e403cbd9451360c8f5a61): "Any redistribution of this data, either in it's original form or any transformed or built upon state, must give contribution to the Lake County Surveyor's Office and may not be used for commercial purposes." First: not re-read, unclear. Second: read it, barred for a commercial debt buyer, while noting the clause speaks of redistribution, so strictly internal use is arguable. The config records it as attribution and no resale and keeps the source. | The owner's reading: does the clause reach internal use? |
| `tx.dallas.cad_roll` (`www.dallascad.org`) | **Checkers split.** First: robots.txt (after three resets) disallows only /HSExemptRes.aspx, /Staff/, /Controls/, /BizObjects/, /Test/, /Acct; the Data Products page carries no use limit: allowed. Second: every connection reset, unreachable. The retry at 23:17 UTC also failed to connect; the resets may be this machine's network path. | A recheck from another network. |

## Allowed, with points worth knowing

- **West Virginia (14):** the ten Software Systems sheriff tax searches (`wv.<county>.delinquent_taxes`
  for Braxton, Clay, Doddridge, Harrison, Lewis, Mercer, Morgan, Preston, Taylor, Webster) and the four
  Compiled Technologies recorder searches (Brooke, Fayette, Wirt, Wayne). robots.txt 404 on all, no
  login, no CAPTCHA, no terms page; only an accuracy disclaimer ("The Braxton County Sheriff disclaims
  any liability and/or loss arising from the use of and/or reliance upon said information.") and a
  bare copyright footer. Both checkers agree, as do the configs.
- **`tn.shelby.tax_sale_parcels`:** the S3 bucket's robots.txt is 403 (no rules); the Trustee's site
  has a ClaudeBot group that does not disallow `/191/Tax-Sale-Schedule`, with `Crawl-delay: 10`. The
  only terms: "All content © 2006-2026 Shelby County Trustee, TN and its representatives. All rights
  reserved."
- **ArcGIS (94 of 96):** robots.txt answers 403 "Invalid URL" (no rules). No service or item text
  limits use. Details: Sacramento's four items now point to the City's Open Data Terms of Use, which
  grant use and carry only warranty and liability terms (the configs say no licence); Kern requires
  copies given to others to name the data providers and carry the disclaimer; several items carry only
  a disclaimer or a placeholder. The items the configs cite for `ia.dubuque.parcels`,
  `oh.champaign.parcels` and `oh.champaign.last_sale` now answer "Item does not exist or is
  inaccessible"; today's service items carry no licence. State-law flags already in the configs
  (`wa.wahkiakum.parcels`, RCW 42.56.070(8)) are not site terms and were not judged.

## Every judgment

Working files (each checker's JSON lines, with the pages read and the time of each check) are under
`data/derived/terms_check_dec28/` on the machine that ran it, which is git-ignored.

| # | Site | Sources | Result | First | Second | robots.txt |
|---|---|---|---|---|---|---|
| 5 | `129.71.117.252` | `wv.brooke.recorder_index` | **allowed** | allowed | allowed | 404 |
| 10 | `129.71.202.7` | `wv.fayette.recorder_index` | **allowed** | allowed | allowed | 404 |
| 15 | `129.71.205.87` | `wv.wirt.recorder_index` | **allowed** | allowed | allowed | 404 |
| 20 | `50.21.77.9` | `wv.tucker.recorder_index` | **unclear** | unclear | unclear | 503 |
| 25 | `braxton.softwaresystems.com` | `wv.braxton.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 30 | `clay.softwaresystems.com` | `wv.clay.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 35 | `doddridge.softwaresystems.com` | `wv.doddridge.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 40 | `ecf.alsb.uscourts.gov` | `us.alsb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 45 | `ecf.caeb.uscourts.gov` | `us.caeb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 50 | `ecf.cob.uscourts.gov` | `us.cob.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 55 | `ecf.flmd.uscourts.gov` | `us.flmd.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 60 | `ecf.gamd.uscourts.gov` | `us.gamd.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 65 | `ecf.iasb.uscourts.gov` | `us.iasb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 70 | `ecf.innd.uscourts.gov` | `us.innd.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 75 | `ecf.laeb.uscourts.gov` | `us.laeb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 80 | `ecf.lawd.uscourts.gov` | `us.lawd.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 85 | `ecf.miwd.uscourts.gov` | `us.miwd.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 90 | `ecf.mssb.uscourts.gov` | `us.mssb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 95 | `ecf.ncwb.uscourts.gov` | `us.ncwb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 100 | `ecf.njb.uscourts.gov` | `us.njb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 105 | `ecf.nysb.uscourts.gov` | `us.nysb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 110 | `ecf.ohsd.uscourts.gov` | `us.ohsd.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 115 | `ecf.paeb.uscourts.gov` | `us.paeb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 120 | `ecf.scb.uscourts.gov` | `us.scb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 125 | `ecf.txeb.uscourts.gov` | `us.txeb.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 130 | `ecf.txwd.uscourts.gov` | `us.txwd.rss` | **allowed (owner ruling)** | unclear | unclear | 404 |
| 135 | `ecf.wieb.uscourts.gov` | `us.wieb.rss` | **allowed (owner ruling)** | unclear | unclear | 200 |
| 140 | `ewingnj.org` | `nj.ewing.tax_sale` | **unclear** | barred | allowed | 200 |
| 145 | `gis1.georgetowncountysc.org` | `sc.georgetown.last_sale` `sc.georgetown.parcels` | **unclear** | unclear | unclear | None |
| 150 | `harrison.softwaresystems.com` | `wv.harrison.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 155 | `lewis.softwaresystems.com` | `wv.lewis.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 160 | `maps.garfield-county.com` | `co.garfield.last_sale` `co.garfield.parcels` | **unclear** | unclear | allowed | 404 |
| 165 | `mercer.softwaresystems.com` | `wv.mercer.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 170 | `morgan.softwaresystems.com` | `wv.morgan.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 175 | `preston.softwaresystems.com` | `wv.preston.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 180 | `records.hidalgocounty.org:8008` | `nm.hidalgo.recorder_index` | **unclear** | unclear | unclear | None |
| 185 | `scgpublic.s3.amazonaws.com` | `tn.shelby.tax_sale_parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ak.lakepen.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ak.lakepen.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ak.valdez.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.alameda.latest_document` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.alameda.ownership_transfers` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.alameda.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.colusa.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.kern.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.mendocino.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.sacramento.building_permits` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.sacramento.building_permits_archive` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.sacramento.business_operation_tax` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ca.sacramento.short_term_rentals` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `co.archuleta.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `co.archuleta.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `fl.broward.tax_certificates` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ga.barrow.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ga.decatur.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ga.echols.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ga.emanuel.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ga.fayette.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ga.spalding.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ga.toombs.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ia.benton.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ia.blackhawk.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ia.dubuque.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ia.wayne.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `ia.wayne.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `il.edgar.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `il.edwards.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `il.effingham.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `il.jersey.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `il.lee.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `il.lee.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `il.randolph.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `in.lake.parcels` | **unclear** | unclear | barred | 403 |
| 190 | `services5.arcgis.com` | `la.west_feliciana.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `la.west_feliciana.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `me.old_orchard_beach.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `me.old_town.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `me.south_portland.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `me.westbrook.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `mi.clinton.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `mi.huron.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `mi.manistee.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `mi.manistee.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `mi.st_joseph.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `mi.st_joseph.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `mn.nobles.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `nc.guilford.tax_delinquent` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `nd.grandforks.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `nh.hanover.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.champaign.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.champaign.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.coshocton.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.medina.delinquent_taxes` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.mercer.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.mercer.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.muskingum.delinquent_taxes` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.muskingum.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.muskingum.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `oh.odnr.oil_gas_wells` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `or.multnomah.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `or.multnomah.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `pa.cameron.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `pa.cameron.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `pa.fayette.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `pa.fayette.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `pa.northumberland.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `pa.northumberland.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `sc.calhoun.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `sc.calhoun.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `sd.brookings.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `tn.rutherford.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `tn.rutherford.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `tx.cameron.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `tx.fort_worth.development_permits` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `tx.harris.tax_judgments` | **barred** | barred | barred | 403 |
| 190 | `services5.arcgis.com` | `ut.morgan.delinquent_taxes` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.charles_city.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.charles_city.property_sales` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.greene.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.king_and_queen.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.mathews.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.mathews.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.powhatan.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.pulaski.last_sale` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.pulaski.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `va.westmoreland.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `wa.wahkiakum.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `wa.wahkiakum.recorder_index` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `wv.bluefield.tax_delinquent` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `wy.hot_springs.last_deed` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `wy.hot_springs.parcels` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `wy.sheridan.last_deed` | **allowed** | allowed | allowed | 403 |
| 190 | `services5.arcgis.com` | `wy.sheridan.parcels` | **allowed** | allowed | allowed | 403 |
| 195 | `taylor.softwaresystems.com` | `wv.taylor.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 200 | `webster.softwaresystems.com` | `wv.webster.delinquent_taxes` | **allowed** | allowed | allowed | 404 |
| 205 | `www.dallascad.org` | `tx.dallas.cad_roll` | **unclear** | allowed | unclear | 200 |
| 210 | `www.waynecountywv.us` | `wv.wayne.recorder_index` | **allowed** | allowed | allowed | 404 |
