# Texas: county clerk real-property indexes and civil money judgments (sweep of 254 counties)

Checked 2026-12-10 from this container with an honest non-browser user agent
(`equity-records-survey/0.1 (non-browser; ...)`). Per site: robots.txt, one landing page, and at most
one small sample. No login, no CAPTCHA, no disclaimer "I Accept" POST, no form submission, no
public-records request. No person's name or address is copied here.

Tags: **BUILDABLE**, **SEARCH-ONLY**, **PAID**, **BLOCKED**, **NOT USEFUL**, plus **UNVERIFIED** where a
host did not answer. Evidence tags: [LIVE] = fetched this session; [DNS] = name lookup only, no HTTP
request; [SEARCH] = web-search snippet only (page not fetched); [PRIOR] = earlier repo notes.

Settled before this sweep (not re-checked): Harris County Clerk RP index (loaded by scripted search),
Harris district civil judgments, Harris JP judgments, Harris tax judgments, Fort Bend constable sales,
Tarrant Constable 3 writ sales, TCEQ civil judgments (all loaded); GovOS `*.tx.publicsearch.us` for
Dallas, Bexar, Tarrant, Denton, Collin (Cloudflare 403); Fort Bend document server (not useful);
Dallas checkbook (out of scope).

Method note: the WebSearch budget for this run ran out after about 15 searches, so the last part of the
sweep (re:SearchTX terms, JP republished data, abstracts as data) relied on direct fetches of known
hosts and the ArcGIS and Socrata catalog APIs, not on web search. Platform membership for the long
tail was found by DNS lookups of vendor host patterns for all 254 county names (from
`src/equity/data/county_fips_2020.csv`), then one landing request per vendor host.

## Q1. Top ~50 counties: clerk records platform, no-login access, robots/terms, cost, history

### Takeaway
None of the 50 most populous counties offers a free bulk real-property index, and most are blocked:
19 are on GovOS PublicSearch (Cloudflare 403 to this client), 12 more are on Tyler Self-Service with a
reCAPTCHA (or reCAPTCHA code present), and El Paso, Fort Bend (old site), Gregg and Ellis disallow all
crawling in robots.txt. The only scriptable plain-form candidates in the top 50 are **McLennan** and
**Taylor** (Tyler Self-Service, disclaimer only, no CAPTCHA, no robots.txt), plus **Fort Bend** and
**Williamson** Tyler Self-Service hosts whose role (current official-records search or not) is
unconfirmed, and **Tom Green** (Tyler EagleWeb with a guest session).

### Cited Findings

**Platform-wide behaviour that decides most rows**
- GovOS PublicSearch robots.txt (same Cloudflare-managed file on every county subdomain): `User-agent: *` / `Content-Signal: search=yes,ai-train=no,use=reference` / `Allow: /`, plus `Disallow: /` for named AI/training crawlers; the file states that content-signal restrictions are "express reservations of rights" under EU Directive 2019/790. Landing pages return HTTP 403 to this client for Williamson, Midland and Dallas [LIVE] — [williamson robots](https://williamson.tx.publicsearch.us/robots.txt), [williamson](https://williamson.tx.publicsearch.us/), [midland](https://midland.tx.publicsearch.us/), [dallas](https://dallas.tx.publicsearch.us/)
- `*.tx.publicsearch.us` DNS is not a wildcard (a nonsense county name does not resolve), so a resolving name means GovOS hosts that county [DNS]. 53 Texas counties resolve (list in Q2).
- Tyler Self-Service hosted at `<county>countytx-web.tylerhost.net`: root returns a Tomcat 404 and `/robots.txt` is a 404 page (no robots rules); `/web/` redirects to `/web/user/disclaimer` titled "Self-Service" [LIVE] — e.g. [McLennan](https://mclennancountytx-web.tylerhost.net/web/user/disclaimer)
- The Tyler Self-Service disclaimer text (McLennan, Webb, Fort Bend read) is a warranty and indemnity notice ("By using this service, in any form, the user agrees to indemnify and hold harmless the County...") and asks users to search spelling variants; it contains no clause banning automated or bulk access. Acceptance is an AJAX POST of the disclaimer form [LIVE] — [McLennan disclaimer](https://mclennancountytx-web.tylerhost.net/web/user/disclaimer), [Webb disclaimer](https://webbcountytx-web.tylerhost.net/web/user/disclaimer)
- Some Tyler Self-Service counties put a Google reCAPTCHA widget (`class="g-recaptcha"`, `recaptcha/api.js`, `data-sitekey`) on the disclaimer page itself (e.g. Hunt); others carry only reCAPTCHA handler code (`addAriaToRecaptchas`, `onCaptchaExpired`) without a widget on the disclaimer, which suggests a CAPTCHA later in the flow; others have no reCAPTCHA code at all [LIVE] — [Hunt](https://huntcountytx-web.tylerhost.net/web/user/disclaimer), [Webb](https://webbcountytx-web.tylerhost.net/web/user/disclaimer), [McLennan](https://mclennancountytx-web.tylerhost.net/web/user/disclaimer)

**Per-county table (top ~50 by population, order approximate; all checks 2026-12-10)**

| County | Platform | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Harris | Custom ASP.NET | cclerk.hctx.net RP.aspx | All RP incl. A/J, T/L, L/P | — | Scripted per day | robots allows | Free search; bulk PAID | settled (loaded) | [PRIOR] |
| Dallas | GovOS PublicSearch | dallas.tx.publicsearch.us | All RP | — | Cloudflare 403 | Content-Signal | — | BLOCKED (settled) | [LIVE] 403 |
| Tarrant | GovOS PublicSearch | tarrant.tx.publicsearch.us | All RP | — | Cloudflare 403 | Content-Signal | Bulk via ncourt PAID [PRIOR] | BLOCKED (settled) | A Tyler host exists but serves no Self-Service app (404) [LIVE] |
| Bexar | GovOS PublicSearch | bexar.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED (settled) | Clerk ArcGIS folder `CC` has only ForeclosuresProd (loaded) and Parcels [LIVE] |
| Travis | Hosted search at tccsearch.org | www.tccsearch.org | All RP | 1840– per county genealogy deck [SEARCH] | Landing 403; robots is Cloudflare-managed Content-Signal file | Content-Signal | — | BLOCKED | `travis.tx.publicsearch.us` does not resolve [DNS] |
| Collin | GovOS | collin.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED (settled) | |
| Denton | GovOS | denton.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED (settled) | |
| Hidalgo | GovOS | hidalgo.tx.publicsearch.us | All RP | — | Cloudflare (platform) | Content-Signal | — | BLOCKED | [DNS] |
| Fort Bend | (a) ccweb.co.fort-bend.tx.us; (b) Tyler Self-Service | (a) ccweb.co.fort-bend.tx.us (b) fortbendcountytx-web.tylerhost.net/web | All RP | 1821– (county page) [SEARCH] | (a) robots `Disallow: /`, landing is a "Just a moment..." challenge; (b) disclaimer only, no reCAPTCHA code | (a) disallow all; (b) no robots file | District Clerk bulk sales PAID [PRIOR] | (a) BLOCKED; (b) SEARCH-ONLY candidate, role UNVERIFIED | County search page links only (a) for vital records and to tylerpaw (courts); whether (b) is the live OPR search is not confirmed |
| El Paso | Custom county app | apps.epcountytx.gov/publicrecords/OfficialPublicRecords | Deeds of trust, liens, other OPR | Deed index books to 1963 on Kofile QuickLinks | Ten documents viewable per search [SEARCH] | robots `User-agent: * Disallow: /` | — | BLOCKED (robots) | |
| Montgomery | GovOS | montgomery.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | Tyler host has no Self-Service app [LIVE] |
| Williamson | GovOS and Tyler Self-Service | williamson.tx.publicsearch.us; williamsoncountytx-web.tylerhost.net/williamsonweb/ | All RP | — | GovOS 403; Tyler page "Williamson County Clerk Online Services", disclaimer, no reCAPTCHA code | Content-Signal / none | — | GovOS BLOCKED; Tyler SEARCH-ONLY candidate, role UNVERIFIED | Which one serves official records today is not confirmed |
| Cameron | GovOS | cameron.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Brazoria | Tyler Self-Service | brazoriacountytx-web.tylerhost.net/web | All RP | 1829– (TexasFile listing) [SEARCH] | reCAPTCHA widget on disclaimer | none | — | BLOCKED (CAPTCHA) | County site 403 to this client; a listing says the county search requires registration [SEARCH] |
| Bell | GovOS | bell.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Galveston | Not determined (county site 403) | galvestoncountytx.gov records-search | RP, court, marriage | — | County site 403; court portal host did not connect | — | — | UNVERIFIED | Listed on Kofile QuickLinks (link directory only) |
| Nueces | GovOS | nueces.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Lubbock | Tyler EagleWeb (county-hosted) | erecord.lubbockcounty.gov/recorder/web | All RP | — | Connection failed from this network | robots.txt redirects to `/recorder` (no rules seen) | — | UNVERIFIED | EagleWeb "About" page exists [SEARCH] |
| Webb | Tyler Self-Service | webbcountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers present | none | — | BLOCKED (likely CAPTCHA), UNVERIFIED | |
| McLennan | Tyler Self-Service | mclennancountytx-web.tylerhost.net/web | All RP | not stated | Disclaimer only, no reCAPTCHA code | no robots file; no automation clause | Free search | **SEARCH-ONLY** | Best top-50 candidate |
| Jefferson | GovOS | jefferson.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Hays | Tyler Self-Service (county-hosted) | erss.co.hays.tx.us/web | All RP | — | reCAPTCHA widget on disclaimer | — | — | BLOCKED (CAPTCHA) | |
| Smith | GovOS | smith.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Brazos | GovOS | brazos.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Ellis | LGS Online Solutions | public.lgsonlinesolutions.com | All RP | — | Landing "Online Records Search" | robots `User-agent: * Disallow: /` | — | BLOCKED (robots) | County clerk page points here [SEARCH] |
| Johnson | GovOS | johnson.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Midland | GovOS | midland.tx.publicsearch.us | All RP | — | 403 | Content-Signal | — | BLOCKED | |
| Ector | Tyler Self-Service | ectorcountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers | none | — | BLOCKED (likely), UNVERIFIED | |
| Guadalupe | GovOS (per GovOS) | guadalupe.tx.publicsearch.us | All RP | — | Name did not resolve today | — | — | BLOCKED (platform) / UNVERIFIED | GovOS customer page [SEARCH] |
| Comal | Not determined | — | OPR | 1974– online [SEARCH] | County hosts did not connect | — | — | UNVERIFIED | |
| Kaufman | Tyler Self-Service | kaufmancountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers | none | — | BLOCKED (likely), UNVERIFIED | |
| Parker | Tyler (hosted) | parkercountytx-web.tylerhost.net | All RP | — | HTTP 502 | — | — | UNVERIFIED | |
| Taylor | Tyler Self-Service | taylorcountytx-web.tylerhost.net/web | All RP | not stated | Disclaimer only, no reCAPTCHA code | no robots file | Free search | **SEARCH-ONLY** | |
| Wichita | Tyler Self-Service | wichitacountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers | none | — | BLOCKED (likely), UNVERIFIED | |
| Grayson | GovOS | grayson.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Gregg | Aumentum Public Access | aumentumpa.greggcounty.texas.gov | Grantor/grantee index | — | "Gregg County Clerk Web Access" | robots `User-agent: * Disallow: /` | — | BLOCKED (robots) | |
| Potter | GovOS and Tyler Self-Service | potter.tx.publicsearch.us; pottercountytx-web.tylerhost.net/web | All RP | — | GovOS 403 (platform); Tyler reCAPTCHA handlers | — | — | BLOCKED | Which is current unconfirmed |
| Randall | Tyler Self-Service | randallcountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers | none | — | BLOCKED (likely), UNVERIFIED | |
| Tom Green | Tyler EagleWeb (hosted) | tomgreentx.countygovernmentrecords.com/TomGreenTXRecorder/web/ | All RP | Since 1982-01-01 (page) | Disclaimer page, "guest" login link (`loginPOST.jsp?guest=true`); no CAPTCHA seen | robots.txt is a 404 page; disclaimer is warranty/indemnity only | Free search | **SEARCH-ONLY** (needs a guest session) | Owner to decide if a guest session counts as a login |
| Rockwall | Tyler Self-Service | rockwalltx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers | none | — | BLOCKED (likely), UNVERIFIED | |
| Hunt | Tyler Self-Service | huntcountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA widget on disclaimer | none | — | BLOCKED (CAPTCHA) | |
| Bastrop | Custom | www.cc.co.bastrop.tx.us | All RP | — | HTTP 503 | — | — | UNVERIFIED | |
| Liberty | Tyler Self-Service | libertycountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA widget | none | — | BLOCKED (CAPTCHA) | |
| Victoria | Not determined | victoriacountytx.gov ("County Clerk Web Access") | All RP | 1838– (TexasFile listing) [SEARCH] | — | — | — | UNVERIFIED | |
| Angelina | Not determined | angelinacounty.net | All RP | 1957– (TexasFile listing) [SEARCH] | Home page has no records-vendor link | — | — | UNVERIFIED | |
| Henderson | Tyler Self-Service | hendersoncountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA widget | none | — | BLOCKED (CAPTCHA) | |
| Orange | Tyler Self-Service | orangecountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers | none | — | BLOCKED (likely), UNVERIFIED | |
| Bowie | Tyler Self-Service | bowiecountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA widget | none | — | BLOCKED (CAPTCHA) | |
| Coryell | Custom app on a bare IP | 24.173.220.132/CoryellPublicRecords (linked from coryellcountyclerk.com) | All RP | — | HTTP 503 | no robots answer | — | UNVERIFIED | |
| Walker | GovOS | walker.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | Tyler host has no Self-Service app |
| Hood, Wise | Tyler Self-Service | hood/wisecountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA widget | none | — | BLOCKED (CAPTCHA) | |
| San Patricio, Nacogdoches | GovOS | *.tx.publicsearch.us | All RP | — | Cloudflare | Content-Signal | — | BLOCKED | |
| Van Zandt | Tyler Self-Service | vanzandtcountytx-web.tylerhost.net/web | All RP | — | reCAPTCHA handlers | none | — | BLOCKED (likely), UNVERIFIED | |

Sources for the table [LIVE unless marked]:
- Travis clerk page linking to tccsearch.org — [Travis County Clerk real property](https://countyclerk.traviscountytx.gov/departments/recording/real-property/); robots — [tccsearch robots](https://www.tccsearch.org/robots.txt)
- Fort Bend — [online record search page](https://fortbendcountytx.gov/government/departments/county-clerk/online-record-search); [ccweb robots](https://ccweb.co.fort-bend.tx.us/robots.txt); [Tyler host](https://fortbendcountytx-web.tylerhost.net/web/user/disclaimer); "1821 to the present" [SEARCH, same county page]
- El Paso — [app](https://apps.epcountytx.gov/publicrecords/OfficialPublicRecords), [robots](https://apps.epcountytx.gov/robots.txt); URL and the "ten documents" note from [SearchSystems TX recorded documents](https://www.searchsystems.net/us/tx/recorded-documents); historic index — [Kofile QuickLinks El Paso](https://kofilequicklinks.com/ElPaso/Default.aspx) [SEARCH]
- Gregg — [Aumentum robots](https://aumentumpa.greggcounty.texas.gov/robots.txt)
- Ellis — [LGS robots](https://public.lgsonlinesolutions.com/robots.txt); clerk page pointer [SEARCH] — [Ellis County Clerk](https://elliscountytx.gov/74/County-Clerk)
- Hays — [erss disclaimer](https://erss.co.hays.tx.us/web/user/disclaimer)
- Tom Green — [EagleWeb disclaimer](https://tomgreentx.countygovernmentrecords.com/TomGreenTXRecorder/web/)
- Lubbock — [About EagleWeb](https://erecord.lubbockcounty.gov/recorder/web/about.jsp) [SEARCH]; connection failed [LIVE]
- Guadalupe — [GovOS customer page](https://govos.com/?p=8590) [SEARCH]
- Comal — [KLRN: records back to 1974 online](https://www.klrn.org/blogs/news/comal-county-records-dating-back-to-1974-now-online/) [SEARCH]
- Brazoria, Victoria, Angelina coverage years — [TexasFile Brazoria](https://www.texasfile.com/texas-deed-records-directory/brazoria-county-clerk/), [TexasFile Victoria](https://www.texasfile.com/texas-deed-records-directory/victoria-county-clerk/), [TexasFile Angelina](https://www.texasfile.com/texas-deed-records-directory/angelina-county-clerk/) [SEARCH]
- Coryell — [Coryell County Clerk](https://coryellcountyclerk.com/) (links the IP app) [LIVE]
- Bexar ArcGIS clerk folder — [maps.bexar.org CC](https://maps.bexar.org/arcgis/rest/services/CC?f=json)

### Inferences
- In the top 50, the realistic scripted path is Tyler Self-Service where no reCAPTCHA is configured: McLennan and Taylor for sure, and Fort Bend and Williamson if their Tyler hosts are the live official-records search. Each would be a per-day search similar to the Harris adapter.
- What a scripted per-day Tyler Self-Service search would need (not tested; acceptance is a POST that this sweep did not send): (1) GET `/web/user/disclaimer`, POST the disclaimer form to get a session cookie; (2) POST the document search form with a recorded-date range of one day and a document type (deed, deed of trust, release, assignment, abstract of judgment, federal tax lien, lis pendens, mechanic's lien); (3) page through the results list; (4) parse grantor, grantee, instrument number, type and date. Result caps and page size are unknown. Images are not needed.
- GovOS controls the largest counties (Dallas, Tarrant, Bexar, Collin, Denton, Hidalgo, Montgomery, Cameron, Bell, Nueces, Jefferson, Smith, Brazos, Johnson, Midland, Grayson). Its Cloudflare wall and Content-Signal reservation make the top of the state unreachable without a paid or negotiated feed.

### Gaps
- Whether the Fort Bend and Williamson Tyler Self-Service hosts are the counties' current official-records search (the county pages fetched did not link them).
- Result caps, paging and document-type codes on Tyler Self-Service: they sit behind the disclaimer POST, which was not sent.
- Galveston, Comal, Victoria, Angelina, Bastrop, Coryell, Lubbock and Parker platforms or access: hosts were 403, 503, 502 or did not connect, and the search budget ran out before vendor pages could be found.
- Bulk-data prices: none found beyond Harris (data sales desk), Tarrant (ncourt, price not shown) and Fort Bend District Clerk [PRIOR]. Travis' $10-per-name staff search fee came from a search summary whose page was not pinned down.
- How deep each Tyler Self-Service index goes (only Tom Green states 1982).

## Q2. Platforms covering the remaining ~200 counties and each platform's access rules

### Takeaway
Two hosted platforms cover about 100 counties and decide them in bulk: **GovOS PublicSearch** (53
counties, all BLOCKED by Cloudflare) and **Tyler Self-Service on tylerhost.net** (48 working hosts out of 54 that resolve:
12 with a CAPTCHA on the disclaimer, 18 with reCAPTCHA code configured, 18 with no CAPTCHA code at all
— the last group is the only scriptable set). Most other small counties appear to rely on **TexasFile**
(free account required, images paid) or **CourthouseDirect** (sign-in), which are login-gated.

### Cited Findings

**Per-platform table (checked 2026-12-10)**

| Platform | Host pattern | Counties found | Access | Robots / terms | Cost | Tag |
|---|---|---|---|---|---|---|
| GovOS (ex-Kofile) PublicSearch | `<county>.tx.publicsearch.us` | 53 [DNS]: Anderson, Bee, Bell, Bexar, Blanco, Brazos, Brewster, Burleson, Cameron, Chambers, Cochran, Coleman, Collin, Dallas, Denton, Freestone, Gillespie, Goliad, Grayson, Grimes, Hidalgo, Hockley, Jefferson, Jim Hogg, Jim Wells, Johnson, Kendall, Leon, Live Oak, Llano, Madison, Matagorda, Medina, Midland, Milam, Montgomery, Nacogdoches, Nueces, Potter, Reagan, Red River, Reeves, Refugio, Rusk, San Patricio, Smith, Starr, Tarrant, Walker, Williamson, Wilson, Young, Zapata (Guadalupe listed by GovOS but did not resolve) | Cloudflare 403 on landing pages | Content-Signal `ai-train=no,use=reference`; named AI crawlers disallowed | Free to browse in a browser; bulk not offered on site | **BLOCKED** |
| Tyler Self-Service, hosted, no CAPTCHA code | `<county>countytx-web.tylerhost.net/web/` | 18: Aransas, Burnet, Calhoun, Carson, Colorado, Dallam, Delta, Donley, Fort Bend*, Kimble, McLennan, Pecos, Polk, Somervell, Taylor, Upshur, Washington, Williamson* (*role unconfirmed) | Disclaimer accept (AJAX POST), then search; Pecos and Upshur open straight on `/web/` | No robots.txt (404); disclaimer has no automation clause | Free search | **SEARCH-ONLY** |
| Tyler Self-Service, reCAPTCHA code configured | same | 18: Andrews, Ector, Erath, Hamilton, Kaufman, Lamar, Lavaca, Mills, Navarro, Orange, Panola, Potter, Randall, Rockwall, Van Zandt, Webb, Wichita, Wood | reCAPTCHA handlers in page; widget not on disclaimer | No robots.txt | Free search | **BLOCKED (likely CAPTCHA)**, UNVERIFIED |
| Tyler Self-Service, CAPTCHA on disclaimer | same | 12: Bowie, Brazoria, Gonzales, Henderson, Hill, Hood, Howard, Hunt, Karnes, Liberty, Waller, Wise | reCAPTCHA widget before any search | No robots.txt | Free search | **BLOCKED (CAPTCHA)** |
| Tyler Self-Service, county-hosted | e.g. `erss.co.hays.tx.us/web` | Hays (others not enumerable) | Hays: reCAPTCHA widget | — | — | BLOCKED (Hays) |
| Tyler hosts with no Self-Service app | `*-web.tylerhost.net` | Brown, Montgomery, Scurry, Tarrant, Walker (404 on `/web/`); Parker (502) | — | — | — | NOT USEFUL / UNVERIFIED |
| Tyler EagleWeb (classic), hosted | `<county>tx.countygovernmentrecords.com/<Name>TXRecorder/web/` (wildcard DNS, cannot enumerate) | Tom Green confirmed | Disclaimer + guest login link | robots 404 | Free search | **SEARCH-ONLY** (guest session) |
| Tyler EagleWeb multi-county portal | `tx.countygovernmentrecords.com/texas/web/` | several (list not read) | Free registration required for searches; most images fee-based [SEARCH] | — | Per-county subscriptions [SEARCH] | **BLOCKED (login)** |
| Tyler EagleWeb, county-hosted | `erecord.lubbockcounty.gov/recorder/web` | Lubbock | Did not connect | — | — | UNVERIFIED |
| Aumentum Public Access | `aumentumpa.<county>...` | Gregg | — | `Disallow: /` | — | **BLOCKED (robots)** |
| LGS Online Solutions | `public.lgsonlinesolutions.com` | Ellis (others not listed on the landing page) | — | `Disallow: /` | — | **BLOCKED (robots)** |
| Custom county apps | various | El Paso (`Disallow: /`), Fort Bend ccweb (`Disallow: /` + challenge), Travis tccsearch.org (Cloudflare), Bastrop (503), Coryell (503) | — | — | — | BLOCKED / UNVERIFIED |
| TexasFile (aggregator) | texasfile.com | Claims all 254 counties [SEARCH] | "Register or login for access (free search)"; images per page | robots.txt allows all (sitemap only) [LIVE]; terms page not found | Free account; images paid | **BLOCKED (login)** / PAID |
| CourthouseDirect | courthousedirect.com/PropertySearch/Texas/<County> | many | "Sign In Here" | — | Paid | **PAID** |
| Kofile QuickLinks | kofilequicklinks.com/<County> | Galveston, Guadalupe, Blanco, El Paso (historic) | Link directories and historic deed-book images | — | — | NOT USEFUL |
| iDocket (court records, not RP) | idocket.com | 70+ counties [SEARCH] | Basic plan about one search a day; paid subscriptions [SEARCH] | robots.txt 404 | Paid | **PAID** |

Sources:
- GovOS DNS: lookups of `<county>.tx.publicsearch.us` for all 254 names; a nonsense name does not resolve [DNS]. Robots and 403 — [williamson robots](https://williamson.tx.publicsearch.us/robots.txt), [midland](https://midland.tx.publicsearch.us/) [LIVE]
- GovOS has merged with Avenu and ITI to form "Neumo" (page title only) — [GovOS news](https://govos.com/?p=10265) [SEARCH]
- Tyler Self-Service classification: one GET of `/web/` (or `/<name>web/`) per host and a count of `g-recaptcha`/`data-sitekey` widget markup versus reCAPTCHA handler code [LIVE] — e.g. [Hunt (widget)](https://huntcountytx-web.tylerhost.net/web/user/disclaimer), [Wichita (handlers)](https://wichitacountytx-web.tylerhost.net/web/user/disclaimer), [Taylor (none)](https://taylorcountytx-web.tylerhost.net/web/user/disclaimer), [Polk](https://polkcountytx-web.tylerhost.net/web/user/disclaimer), [Washington](https://washingtoncountytx-web.tylerhost.net/web/user/disclaimer), [Pecos](https://pecoscountytx-web.tylerhost.net/web/)
- Multi-county EagleWeb registration and the Tom Green guest link — [SearchSystems TX recorded documents](https://www.searchsystems.net/us/tx/recorded-documents) [fetched summary]
- TexasFile free login for search — [TexasFile Guadalupe](https://www.texasfile.com/texas-deed-records-directory/guadalupe-county-clerk/) [SEARCH]; robots — [texasfile robots](https://www.texasfile.com/robots.txt) [LIVE]
- CourthouseDirect sign-in — [CourthouseDirect Travis](https://www.courthousedirect.com/PropertySearch/Texas/Travis) [SEARCH]
- iDocket coverage and tiers — [eFileTexas iDocket](https://efiletexas.gov/Service-Providers/iDocket.htm) [SEARCH]
- Kofile QuickLinks — [Galveston](https://kofilequicklinks.com/GalvestonTX) [LIVE]

### Inferences
- About 150 small counties were not matched to a platform. Many likely use TexasFile or CourthouseDirect only, or a county-hosted EagleWeb or Self-Service that DNS patterns cannot find. They are low value next to the 18 no-CAPTCHA Tyler counties, which already cover the scriptable part of the long tail.
- Tyler configures the CAPTCHA per county, so the no-CAPTCHA list can change without notice. A loader should check for `g-recaptcha` on every run and stop if one appears.
- The 18 no-CAPTCHA Tyler counties are mostly small (largest: McLennan, Taylor, then Fort Bend and Williamson if confirmed); together they would add perhaps a few hundred recordings per business day — an estimate, not measured.

### Gaps
- CountyFusion (Kofile `countyfusion*.kofiletech.us`) and Cott RecordHub use in Texas: not determined (county is a URL parameter, so DNS cannot find it, and the search budget was exhausted).
- The full list of counties on `tx.countygovernmentrecords.com` and on LGS Online Solutions.
- TexasFile's terms of use (page URL not found) and any automation clause.

## Q3. Free bulk Texas civil money judgments beyond what is loaded (district, county court at law, JP; OCA; re:SearchTX)

### Takeaway
One new free source: **Texas Housers (TxLIHIS) publishes Bexar County JP eviction case files as public
ArcGIS layers for 2023 and 2024**, with defendant name and address, plaintiff, judgment date, disposition
and a money-judgment amount (14,595 of 25,688 2024 rows carry an amount). Everything else checked is
CAPTCHA-gated (Tyler Odyssey portals for Dallas and Travis), 403 (re:SearchTX), aggregate-only (OCA,
Travis Civil Insights), or paid (iDocket, district-clerk bulk sales).

### Cited Findings

**BUILDABLE**
- **Bexar County JP evictions 2024 (TxLIHIS)**, public Feature Layer "2024 all eviction filings" [LIVE] — [layer](https://services6.arcgis.com/rGCExTjHPh7S4Hx0/arcgis/rest/services/2024_Bexar_County_Evictions__2__WFL1/FeatureServer/0), [item](https://www.arcgis.com/home/item.html?id=c5faca7f620b44e8ba54732f72de4b8a), [dashboard](https://www.arcgis.com/home/item.html?id=83465a2fe45b4da0b982dd20bd87d206)
  - 25,688 rows; file dates 2024-01-02 to 2024-12-31.
  - Fields: ID, Precinct, Case_ (JP case number), File_Date, Judgment_DT (text `MM/DD/YYYY`), Plaintiff, Person_Alias_ID, Pl_Phone, Pl_Address/City/State/Zip, Defendant, Def_Address, City, State, Zip, Status, Disp__Date, Disp__Amt (text such as `1,573.00`), Case_Type_Desc (EVICTION), Disposition, Latitude, Longitude.
  - 14,595 rows have Disp__Amt. Dispositions: Default Judgments 9,695; Judgment for Plaintiff 5,391; Take Nothing 27; Agreed 18; dismissals and appeals a few dozen; blank 10,509.
  - Access: public, anonymous `query`, maxRecordCount 2,000 (page with resultOffset); data last edited 2025-10-17, item modified 2025-12-03. No license or access-information text on the item.
- **Bexar County JP evictions 2023 (TxLIHIS)**, "2023 all eviction filings" [LIVE] — [layer](https://services6.arcgis.com/rGCExTjHPh7S4Hx0/arcgis/rest/services/2023_all_eviction_filings/FeatureServer/0), [item](https://www.arcgis.com/home/item.html?id=c983bb378a1c46a28c2e32fb33b06f4d)
  - 22,927 rows, 11,992 with a non-blank Disp__Amt; same court fields plus geocoder columns (CensusMatch, Accuracy_Score and so on). Data last edited 2024-08-19. Public, no license text.
- The same account also publishes tract and precinct aggregates and "top evicting properties" layers (aggregates, NOT USEFUL for judgments) [LIVE] — [ArcGIS owner search API](https://www.arcgis.com/sharing/rest/search?f=json&q=title%3A%22eviction%20filings%22)

**BLOCKED**
- Tyler Odyssey "Smart Search" court portals: Dallas County and Travis County pages carry `Settings.CaptchaEnabled = True` and reCAPTCHA markup [LIVE] — [Dallas courts portal](https://courtsportal.dallascounty.org/DALLASPROD/Home/Dashboard/29), [Travis Odyssey portal](https://odysseyweb.traviscountytx.gov/Portal/Home/Dashboard/29)
- re:SearchTX (statewide e-filing search): the FAQ page and robots.txt both return HTTP 403 to this client [LIVE] — [re:SearchTX FAQ](https://research.txcourts.gov/CourtRecordsSearch/Assets/site/faq/TX_faq_Jan_1_2022.html)
- Fort Bend courts `tylerpaw.fortbendcountytx.gov/PublicAccess` answered with a redirect loop (302) [LIVE] — [Fort Bend PublicAccess](https://tylerpaw.fortbendcountytx.gov/PublicAccess/default.aspx); UNVERIFIED. Galveston's court portal did not connect.

**NOT USEFUL**
- Travis County "Civil Insights" dataset page is a set of embedded Qlik charts (no file download); the Travis open-data portal lists only delinquent parcels, property tax, voter registration and this dashboard [LIVE] — [Travis open data](https://www.traviscountytx.gov/open-data-portal), [Civil Insights dataset](https://courtsdata.traviscountytx.gov/CivilInsights/Dataset)
- Socrata catalog, all Texas domains, for judgment, civil cases, court cases, lien, eviction, justice of the peace, lis pendens, foreclosure, county/district clerk, garnishment, writ of execution, constable: only TCEQ civil judgments and administrative orders (already loaded), OCA caseload counts (`8qme-eqs9`, `t2fh-6f7n`, `hp5g-u8vi`), Austin municipal-court and community-court caseload files, City of Dallas code violations, and a Texas Lottery/Bingo contested-case orders table (`inib-aewu`, not inspected) [LIVE] — [Socrata catalog API](https://api.us.socrata.com/api/catalog/v1?q=judgment), [OCA landlord/tenant caseload](https://data.texas.gov/d/8qme-eqs9)
- Bexar County's own ArcGIS has no court layers beyond the clerk's foreclosure notices (loaded) [LIVE] — [maps.bexar.org services](https://maps.bexar.org/arcgis/rest/services?f=json)
- Debt Collection Lab and January Advisors publish Texas data only in aggregate or de-identified form [PRIOR] — see `Republished court judgment datasets/github_and_data_repos.md`.

**PAID**
- iDocket: free Basic plan of about one search a day, paid subscriptions, 70+ counties [SEARCH] — [eFileTexas iDocket](https://efiletexas.gov/Service-Providers/iDocket.htm)
- Fort Bend District Clerk and Tarrant County Clerk bulk data [PRIOR].

### Inferences
- The Bexar eviction layers are case-level JP money judgments with debtor addresses, the same kind of data as the loaded Harris JP extract, so the Harris JP mapping (judgment date, amount, plaintiff as creditor, defendant as debtor) should carry over. Rows without Disp__Amt or with dismissal dispositions should be dropped. Amounts are text with commas and need parsing.
- They are a third-party republication (Texas Housers obtained the court data; the item does not say how) with no licence. Treat as a lead source to verify against the court record. Eviction judgments are also housing records: CLAUDE.md already forbids using scores for housing decisions, and that applies here.
- The 2023 and 2024 layers are separate one-year snapshots; a 2025 layer may appear, but nothing shows the publisher will keep them current.
- Elsewhere in Texas, court judgments beyond Harris are reachable only through CAPTCHA portals or paid feeds; a Public Information Act request does not reach the judiciary (Gov't Code 552.003 excludes it) [PRIOR, unverified].

### Gaps
- re:SearchTX terms and account rules could not be read (403), and the search budget ran out before a search for them.
- Other Texas Housers, CPAL (North Texas Eviction Project) or Austin-area eviction datasets with names and amounts: not checked (the GitHub API call for the CPAL repository failed to parse; no search budget left). The prior note says CPAL's repo holds "source data" from county sources or January Advisors [PRIOR].
- Odyssey portals in other large counties (Tarrant, Collin, Denton, Williamson, Montgomery, El Paso, Hidalgo, Galveston) were not each checked; Tyler's portal template carries the CAPTCHA setting per site.
- County court at law and district clerk civil judgments with amounts as bulk files outside Harris: none found.

## Q4. Abstracts of judgment as data, and the ranked list of BUILDABLE sources

### Takeaway
No Texas county publishes abstracts of judgment (or federal tax liens, mechanic's liens, lis pendens)
as open data. They exist only in each clerk's real-property index (Property Code §52.004), so the only
free routes are scripted per-day searches of the Harris index (loaded) and of the 18 no-CAPTCHA Tyler
Self-Service counties (plus Tom Green's EagleWeb if a guest session is acceptable).

### Cited Findings
- Property Code §52.004 requires the county clerk to record each abstract of judgment and index it by plaintiff and defendant [PRIOR] — [Tex. Prop. Code 52.004](https://codes.findlaw.com/tx/property-code/prop-sect-52-004/)
- The ArcGIS search API for "abstract of judgment", "judgment lien", "civil judgment", "lis pendens", "official public records", "deed records", "paving/demolition/weed/mowing lien", "foreclosure notices" and "trustee sale" with Texas returned no clerk index or lien layers (only unrelated parcel, planning and election layers, plus the TxLIHIS eviction items) [LIVE] — [ArcGIS search API](https://www.arcgis.com/sharing/rest/search?f=json&q=%22abstract%20of%20judgment%22%20AND%20Texas)
- Bexar's clerk publishes only foreclosure notices as a layer (already loaded) [LIVE] — [maps.bexar.org CC](https://maps.bexar.org/arcgis/rest/services/CC?f=json)
- The Socrata catalog has no Texas recorder or lien index dataset (see Q3) [LIVE] — [Socrata catalog API](https://api.us.socrata.com/api/catalog/v1?q=lien)

**Ranked list (checked 2026-12-10)**

| Rank | Source | Tag | Why this rank |
|---|---|---|---|
| 1 | Bexar JP evictions 2024 (TxLIHIS ArcGIS) | **BUILDABLE** | 14,595 money judgments with defendant address, judgment date and amount; public query API; second-largest county |
| 2 | Bexar JP evictions 2023 (TxLIHIS ArcGIS) | **BUILDABLE** | 11,992 rows with an amount; same layout; static snapshot |
| 3 | McLennan County Clerk, Tyler Self-Service | SEARCH-ONLY | Largest confirmed no-CAPTCHA RP index; would need a per-day scripted search after the disclaimer POST |
| 4 | Taylor County Clerk, Tyler Self-Service | SEARCH-ONLY | Same platform and rules |
| 5 | Fort Bend and Williamson Tyler Self-Service hosts | SEARCH-ONLY if confirmed | Large counties, but whether these hosts are the live OPR search is unconfirmed |
| 6 | Tom Green, Tyler EagleWeb (guest) | SEARCH-ONLY | Index since 1982; needs a no-credential guest session (owner decision) |
| 7 | Other no-CAPTCHA Tyler counties: Polk, Washington, Burnet, Calhoun, Colorado, Upshur, Aransas, Pecos, Somervell, Carson, Delta, Dallam, Donley, Kimble | SEARCH-ONLY | Small counties; one adapter covers all of them |

### Inferences
- A single Tyler Self-Service adapter (per county: host, disclaimer flow, document-type codes) would unlock ranks 3 to 7 together, the same way the Harris adapter works one recording day at a time. Its value is small next to the GovOS counties, which hold most Texas property.
- The Self-Service index, like Harris', is unlikely to carry amounts or addresses on abstracts. Matching would rely on names and the debtor's other records.
- For the big GovOS and Odyssey counties the remaining options are paid bulk feeds or a negotiated data agreement. A Public Information Act request for a clerk index export is legally strong in Texas [PRIOR], but this sweep sent none.

### Gaps
- Whether any Tyler Self-Service county exposes a "daily recordings" report or RSS that would avoid per-type searches (it sits behind the disclaimer).
- Document-type codes for abstracts, tax liens, mechanic's liens and lis pendens on each Tyler county (behind the disclaimer).
- Search budget exhausted: no search was run for county-specific abstract-of-judgment lists, Texas Housers datasets for other counties, or re:SearchTX terms. A follow-up run could close these.
