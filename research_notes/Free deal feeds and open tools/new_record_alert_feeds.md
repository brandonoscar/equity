# Free US feeds that push or publish NEW deals and NEW court/land records (webhooks, RSS/Atom, iCal, email alerts, change feeds)

Evidence labels: **[LIVE 2026-12-14]** = probed from this session with curl on 2026-12-14. **[DOC]** = official documentation page fetched. **[SEARCH]** = seen only in a search-result summary, not fetched. **[PRIOR]** = probed 2026-11-23 in the repo's earlier note `research_notes/Data source gap analysis/government_sales.md` (URL given is the underlying source). Effort and payoff ratings are my inferences, not facts from sources. No real private person's name or address is recorded here: feed entries I looked at are described by type only.

Bottom line on "20/80 webhooks of new deals": almost no free public-sector source pushes **webhooks**. The only free webhook producer found is CourtListener (federal courts), and even that is limited on the free tier. The free 80% comes from (1) polling change signals the platform already reaches (ArcGIS `dataLastEditDate`, Socrata `rowsUpdatedAt`/`:updated_at`, CourtListener Atom search feeds, Federal Register RSS) and (2) email alerts (county recorder "fraud alert" services, state case trackers) dropped into a mailbox and parsed deterministically.

## Q1. CourtListener (Free Law Project): webhooks, alerts, feeds, @recap.email

### Takeaway
CourtListener delivers five webhook event types (docket alert, search alert, RECAP fetch, old-docket report, pray-and-pay). The free tier is small: 5 docket alerts (+10 with the RECAP extension) and 5 *daily* RECAP search alerts. The best free item is that its **Atom search feeds work without an account**. A court-filtered RECAP query such as "default judgment" in two Ohio districts returned 20 current filings. Separately, the default API limit for new tokens fell sharply in May 2026, which may affect the repo's existing CourtListener adapters.

### Cited Findings
- **Webhook event types and payloads:** Docket Alert (type 1) sends a `results` list of new docket entries in Docket Entry API format. Search Alert (2) sends `results` in Search API format plus the `alert` object. RECAP Fetch (3) fires when a fetch request finishes. Old Docket Alerts Report (4) lists alerts on terminated or dormant cases, with `old_alerts` (due for disablement soon) and `disabled_alerts`. Pray and Pay (5) fires only when a prayer's status changes to GRANTED. — [CourtListener webhooks doc](https://wiki.free.law/c/courtlistener/help/api/webhooks/about) [DOC]
- **Webhook mechanics:** each event is JSON with `payload` and `webhook` keys and an `Idempotency-Key` header ("a unique 128 bit UUID that corresponds to each event"). Any non-2xx response, or no response within **one second**, counts as a failure. Failed events are retried up to **7 times** with exponential backoff (first retry about 3 minutes, multiplier 3x, about 54 hours in total). The endpoint is disabled after 8 failures; re-enabling it retries the previous two days of events. Events come from **34.210.230.218** and **54.189.59.91**. The doc says "our webhook system does not have an authentication mechanism to verify that a POST to your endpoint came from CourtListener." — [webhooks doc](https://wiki.free.law/c/courtlistener/help/api/webhooks/about) [DOC]
- **Cost and terms for webhooks:** Free Law Project says it may "charge reasonable fees to organizations using advanced features like Webhooks and APIs," and that organizations starting webhook projects are contacted to set up an agreement. No free-tier webhook quota is stated. — [webhooks doc](https://wiki.free.law/c/courtlistener/help/api/webhooks/about) [DOC]
- **Docket alerts:**
  - Free users get "5 docket alerts for free," with a bonus of 10 for anyone who has the RECAP Extension installed. Members get as many as they need. The page says CourtListener "monitors for commercial usage" and offers bulk commercial rates. — [Docket Alerts for PACER](https://wiki.free.law/c/courtlistener/help/alerts/docket-alerts-for-pacer) [DOC]; the same 5 + 10 policy was first announced in 2018 — [free.law 2018](https://free.law/2018/08/21/announcing-pacer-docket-alerts-for-journalists-lawyers-researchers-and-the-public/) [SEARCH]
  - Updates come mainly from court-provided RSS feeds. Active cases alert "within seconds"; quiet cases may alert late or never.
  - Courts listed with **no RSS feeds**: the 1st, 3rd, 5th, 7th, 8th and 9th Circuits, and the districts N.D. Ala., N.D. Fla., N.D. Ga., S.D. Ga., E.D. Ky., D. Md., N.D. Miss., W.D.N.Y., D.N.D., E.D. Okla., N.D. Okla., M.D. Pa., E.D. Va., W.D. Mich. and E.D.N.C.
  - Supreme Court alerts are email-only for now.
  - Source for the last three points: [Docket Alerts for PACER](https://wiki.free.law/c/courtlistener/help/alerts/docket-alerts-for-pacer) [DOC]
- **RECAP search alerts (launched June 2025):** alerts on new matches in the PACER archive, for "cases only, or for both cases and filings."
  - Free tier: non-members get **0 real-time and 5 daily** alerts.
  - Member tiers: $10/mo (5 real-time, 10 daily), $25 (10, 25), $50 (25, 50), $100 (50, 100). Commercial licensing is available.
  - Example query uses: track nature-of-suit codes; limit to initial complaints with Document # = 1.
  - Source: [free.law 2025-06-18](https://free.law/2025/06/18/recap-search-alerts-for-pacer/) [DOC]
- **Alert API:**
  - `/api/rest/v4/alerts/` takes `name`, `query` and `rate` (`rt`, `dly`, `wly`, `mly`). For RECAP, `alert_type` is `d` (new cases only) or `r` (cases and filings).
  - Queries that average **more than 30 hits per day are rejected with HTTP 400**, and the response returns `estimated_hits`. Going over your allowance returns 403.
  - "Webhook events are always sent in real time."
  - `/api/rest/v4/docket-alerts/` takes a `docket` id. "Docket alerts are always sent as soon as an update is available."
  - Source: [Alert API doc](https://wiki.free.law/c/courtlistener/help/api/rest/v4/alerts) [DOC]
- **API rate limits (changed in 2026):**
  - The v4 overview says: "By default, authenticated users may make up to 5 requests per minute, 50 requests per hour, and 125 requests per day." A Usage API reports your limits and has its own throttle. — [v4 overview](https://wiki.free.law/c/courtlistener/help/api/rest/v4/overview) [DOC]
  - The 2026-05-07 post says the old default was "5,000 API requests per hour out of the box." Users who had made 1,000 or more requests keep their existing rate. The same post opens full API access, including the PACER APIs, to any account holder. — [free.law 2026-05-07](https://free.law/2026/05/07/api-included-in-memberships/) [DOC]
- **Free Atom search feeds, no token [LIVE 2026-12-14]:**
  - `https://www.courtlistener.com/feed/search/?type=r&q=foreclosure` returned HTTP 200 `application/atom+xml` with 20 entries. Each entry links to a RECAP docket entry (`/docket/<id>/<entry>/<slug>/`).
  - A court-filtered query `?type=r&q="default judgment"&court=ohsd ohnd&order_by=entry_date_filed desc` returned 20 entries, the newest dated 2026-12-14.
  - `type=o` (opinions) also works.
  - Unauthenticated `/api/rest/v4/search/` and `/api/rest/v4/alerts/` returned **401**.
  - `/robots.txt` returned a CloudFront 403 to my client, so I could not check robots rules for `/feed/`.
  - Source: [feed endpoint](https://www.courtlistener.com/feed/search/?type=r&q=foreclosure)
- **@recap.email:** a free personal address you add as a secondary recipient on a PACER account. CourtListener then receives your PACER notification emails (NEFs), adds the filings to RECAP and emails you the linked document. You can auto-subscribe to docket alerts for those cases. — [free.law 2022](https://free.law/2022/08/26/personal-recap-dot-email-addresses/) [SEARCH]; [webhooks doc](https://wiki.free.law/c/courtlistener/help/api/webhooks/about) (auto-subscribe) [DOC]

### Inferences
- "New civil judgments in court X" fits a RECAP search alert or an Atom feed with `court=` plus phrases such as "default judgment", "judgment in favor", "writ of execution", "abstract of judgment" and "order of sale". Broad queries will exceed the 30-hits/day cap on alerts, but the Atom feed has no such cap. It returns only the 20 newest items, so a busy query must be polled often enough not to miss items. **Effort about 2–4 h** (the repo's `ecf_rss.py` already parses feeds). **Payoff medium-high** for business debtors in federal court.
- "New cases naming a party" works today: a RECAP alert or Atom feed on a quoted party name with `alert_type=d`. That gives each watchlist business debtor a federal-court tripwire. It is federal only (no state courts).
- Webhooks are worth it only with a membership or an agreement. The free tier's 5 daily alerts fit 5 high-value watch names. The receiver needs to answer within 1 second, allow-list the two IPs, de-duplicate on `Idempotency-Key`, and live at a long random URL. **Effort about 1–2 days** for a small receiver plus a queue, wired into `equity.watch`.
- @recap.email is useful only where the business itself is a party or counsel in federal cases (for example as a creditor in bankruptcy). It then turns NEFs into free RECAP documents and docket-alert webhooks.
- **Risk to existing adapters:** if the repo's CourtListener token was created after 2026-05-07, or had fewer than 1,000 requests before then, the docket and bankruptcy adapters may now be throttled to 125 requests/day. Check with the Usage API.

### Gaps
- Not stated anywhere I read: whether free-tier *daily* search alerts can be delivered by webhook, or whether webhooks need a membership or agreement. "Webhook events are always sent in real time" conflicts with the free tier's 0 real-time alerts.
- No published rate limit or terms for the `/feed/search/` Atom endpoints. The robots.txt could not be read (CloudFront 403).
- I did not confirm whether docket alerts and search alerts share one quota.

## Q2. County recorder "property fraud alert" / recording notification services

### Takeaway
Free email (sometimes phone or SMS) alerts when a document is recorded under a watched name are common:
- every Florida county (via the clerks, since January 2025);
- Fidlar's "Property Fraud Alert" network (38 Texas counties alone, per a January 2025 report);
- Kofile-based systems (Denver "FraudSleuth");
- many single-county systems (Multnomah OR, Pima AZ, Fresno CA, El Dorado CA, Santa Cruz CA, Washoe NV, Alachua FL, Flathead MT, Sedgwick KS, Dane WI, Jefferson CO and others).

They are built for subscribers protecting **their own** name. Most pages don't say whether you may watch someone else's name. None I read offers an API or webhook. Each county needs its own manual signup. So this is phase 2: free push, but registration-based and purpose-limited.

### Cited Findings
- **Florida, all 67 counties:** the Clerks of Court and Comptrollers offer "free property alert services," described as "opt-in, subscription-based programs." An alert is sent when a deed, mortgage or other record is recorded "in their name." Channels vary by county (SMS, phone and/or email). The article says "residents and business owners may receive alerts." It names no vendor and doesn't say whether non-owners may enroll. Published 2025-01-29. — [Florida Bar News](https://www.floridabar.org/the-florida-bar-news/clerks-say-free-property-alerts-now-available-in-all-67-counties/) [DOC]
- **Fidlar Property Fraud Alert:** "Constituents sign up for the free service" and "will be notified any time there is recording activity associated with their name," by phone call or email. The page states no eligibility rules or county count. — [Fidlar](https://fidlar.com/PropertyFraudAlert.aspx) [DOC]
  - Fidlar's site listed 38 Texas counties in January 2025 (Tarrant, Rockwall and Ellis among them), and Dallas News reported software flaws in Texas county alert systems. — [Dallas News 2025-01-06](https://dallasnews.com/news/watchdog/2025/01/06/property-fraud-alerts-software-flaws-texas-counties) [SEARCH; article behind a paywall redirect]
  - Fidlar is also used in Illinois (Jo Daviess, White), Indiana (Knox, Lake) and North Dakota (Cass, Wells). — [Jo Daviess](https://www.jodaviesscountyil.gov/departments/clerk___recorder/property_fraud_alert.php), [Cass ND agreement](https://docs.casscountynd.gov/WebLink/0/doc/4667842/Page3.aspx) [SEARCH]
  - The participating-county list is at propertyfraudalert.com, which returned only a page title to my fetch.
  - Knox IN: "If a county charges a subscription fee, each name entered will be charged" (so some counties charge), and "the last name spelling, or business name spelling of the subscription name must match exactly." — [Knox County IN](https://knoxcounty.in.gov/?p=7580) [SEARCH]
- **Multnomah County OR (PRAS):**
  - Free; up to **10 party names per email address**; each alert links to the recorded document in the Digital Research Room.
  - It covers only documents recorded after signup. It advertises "same-day email alerts when documents are indexed" but warns that "indexing is not same day."
  - The page doesn't restrict monitoring other people's names and doesn't address automated registration or commercial use.
  - Source: [Multnomah PRAS](https://multco.us/info/property-recording-alert-service-pras) [DOC]
- **Other examples:**
  - Alachua FL: monitor up to 10 names or variations per registered email. — [Alachua Clerk](https://alachuacounty.us/Depts/Clerk/pages/recordingnotificationservice.aspx) [SEARCH]
  - Pima AZ "Fraud Notify": alerts for an individual or business name. The page returned 403 to my fetch. — [Pima Recorder](https://recorder.pima.gov/FraudNotify) [SEARCH]
  - Fresno CA: alerts on name **or APN**. — [Fresno](https://fresnocountyca.gov/Departments/Recorder/Property-Owners-Alert) [SEARCH]
  - Denver "FraudSleuth" runs on Kofile and covers only documents recorded in Denver. — [Denver](https://www.denvergov.org/Government/Agencies-Departments-Offices/Agencies-Departments-Offices-Directory/Denver-Clerk-and-Recorder/Recording-Division/find-records/sign-up-for-fraud-sleuth) [SEARCH]
  - Other single-county programs: Washoe NV RNS ([Washoe](https://washoecounty.gov/recorder/faq/RNS/10_what_is_rns.php)), Brown SD (a CTWeb "fraud detection" page: [Brown SD](https://filedirector.browncounty.sd.gov/CTWeb/frauddetection.aspx)), Flathead MT, Sedgwick KS, Weakley TN, Jefferson CO, El Dorado CA and Santa Cruz CA (FraudNotify, 2025 press release). — search results [SEARCH]
- A Louisiana clerks' association summary of "County Fraud Detection Services" (July 2023) exists. — [LTAC PDF](https://ltac.memberclicks.net/assets/docs/July%202023%20County%20Fraud%20Detection%20Services.pdf) [SEARCH; not opened]

### Inferences
- Payoff for this platform is the highest of any free push source: a new deed out of a watched debtor's name is the fraudulent-transfer signal `transfers.py` badges, and a new mortgage changes net equity. Coverage is per county and only after signup.
- **Purpose caution:** these services exist so people can watch their own names. Monitoring a debtor's name is not prohibited on the pages I read (Multnomah), but it isn't invited either. Florida's article frames enrollment around owners and residents. Before enrolling third-party names, confirm each county's terms. A judgment creditor watching its own judgment debtors is the most defensible use. Never automate the signup forms, which may have CAPTCHAs and are registration flows.
- Wiring: a dedicated mailbox, then IMAP polling, then a deterministic per-vendor parser (Fidlar, Kofile, Tyler/Landmark-style templates). Each parsed alert becomes a `watch` event that links to the county document, then gets verified against the lake. **Effort about 1–2 days** for the mailbox and parsers, plus about 15–30 minutes of manual signup per county per batch of names. **Payoff high per watched debtor.**
- Exact-match name rules (Knox) mean the platform should enroll name variants (with and without middle initial, and the business suffix forms), within the 10-names-per-email limits.

### Gaps
- No complete vendor list or county count was retrievable: propertyfraudalert.com gave only its title. I found no Tyler/Eagle- or Landmark-branded alert product page.
- No page I read states whether a non-owner may monitor another person's or business's name, except that Multnomah is silent on it.
- Alert email formats (which fields: document type, instrument number, parties, link) are unconfirmed for Fidlar and Florida.

## Q3. Government property sales with feeds or APIs (HUD, VA, USDA, Fannie, Freddie, GSA, Treasury/USMS, IRS, FDIC)

### Takeaway
Only **GSA Auctions** has a real API (free api.data.gov key), and it carries almost no real property. HUD REO is available as a public ArcGIS layer, which the repo already uses, and now has a cheap `dataLastEditDate` change signal. Every other federal or GSE REO outlet is a website with no feed. Several forbid robots (HUD Home Store, realestatesales.gov) or block non-browser clients (FDIC, USMS). None pushes alerts without an account.

### Cited Findings
- **GSA Auctions API [LIVE 2026-12-14]:** `https://api.gsa.gov/assets/gsaauctions/v2/auctions?api_key=DEMO_KEY&format=JSON` redirects to a JSON file of **952 lots**. Fields include saleNo, lotNo, aucStartDt, aucEndDt, itemName, property address/city/state/zip, auctionStatus, highBidAmount, biddersCount, reserve, agencyName, contractOfficer and itemDescURL. Only 2 lot names looked like real property (one a manufactured home), and 5 lots mentioned the IRS. A prior probe saw `DEMO_KEY` limited to `x-ratelimit-limit: 10`. — [GSA Auctions API](https://api.gsa.gov/assets/gsaauctions/v2/auctions?api_key=DEMO_KEY&format=JSON); [PRIOR] same URL, 740 lots on 2026-11-23
- **HUD REO:**
  - The repo's `hud_reo.py` uses HUD's public ArcGIS layer (about 600 homes, no price or bid deadline). — [HUD SF_REO layer](https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/SF_REO/FeatureServer/0)
  - [LIVE 2026-12-14] The layer exposes `editingInfo` = {lastEditDate, schemaLastEditDate, dataLastEditDate} = 1792776644938 ms. The service capabilities are `Query,Extract`, with no ChangeTracking or Sync.
  - HUD Home Store serves `robots.txt: Disallow: /`. — [robots](https://www.hudhomestore.gov/robots.txt) [PRIOR]
  - HUD's mailing lists "will not send you HUD property listings". HUD RSS covers news only. — [HUD mailing lists](https://hud.gov/subscribe/mailinglist), [HUD RSS](https://hud.gov/rss) [SEARCH]
- **VA REO (VRM):**
  - [LIVE] robots.txt disallows only /Auth, /Error, /User and /Lead, and points to a third-party-hosted sitemap. That sitemap has 25,000 `<loc>` entries, **all with the same `lastmod` 2026-12-12T12:11**, so it is useless as a per-listing change signal. — [VRM robots](https://www.vrmproperties.com/robots.txt)
  - No feed or export. — [PRIOR](https://www.vrmproperties.com/)
- **USDA RD/FSA REO:** server-rendered search forms with state required and no export; 16 single-family listings on 2026-11-23. — [searchSFH](https://properties.sc.egov.usda.gov/resales/public/searchSFH) [PRIOR]. `resales.usda.gov` did not respond to my client [LIVE].
- **Freddie Mac HomeSteps:** [LIVE] still online ("Freddie Mac real estate sales unit"). robots.txt disallows `/search/`, so search-result pages are off limits to crawlers. — [HomeSteps robots](https://www.homesteps.com/robots.txt)
- **Fannie Mae HomePath:** [LIVE] `/robots.txt` returns a JavaScript app shell, not a robots file. No API or feed found. — [HomePath](https://homepath.fanniemae.com/robots.txt)
- **FDIC owned real estate:** [LIVE] `fdic.gov/buying/owned/` returned 403 (Akamai) to a non-browser client.
- **Treasury forfeited real property (CWS):** a static HTML "Upcoming Auctions" page, about 10 properties; [LIVE] no RSS, XML or ICS link on the page. — [Treasury realprop](https://www.treasury.gov/auctions/treasury/rp/realprop.shtml)
- **US Marshals:** asset-forfeiture pages returned 403 to non-browser clients. — [USMS](https://www.usmarshals.gov/what-we-do/asset-forfeiture/property-for-sale) [PRIOR]
- **GSA real property:** `realestatesales.gov` has `robots.txt: Disallow: /`. — [robots](https://realestatesales.gov/robots.txt) [PRIOR]; its terms page exists ([terms](https://realestatesales.gov/terms/)) [SEARCH; clause not read]
- **IRS:** IRS auction pages moved (`irs.gov/compliance/irs-auctions` returned 404 on 2026-11-23). [PRIOR]
- **Ginnie Mae, state surplus property:** no feed found in this pass. State and city surplus layers on ArcGIS and Socrata are listed in the earlier note. — [PRIOR note](https://hub.arcgis.com/api/search/v1/collections/all/items?q=surplus%20property)

### Inferences
- For the "deal aggregator" goal, the cheap wins are polling and diffing: the HUD layer gated on `dataLastEditDate`, GSA Auctions JSON diffed on saleNo+lotNo (low real-estate yield), and a page-change monitor on the Treasury realprop page. Each takes **2–4 h**. **Payoff low-medium**: REO is government-owned, so there is no debtor equity, but these are listings for the aggregator.
- Fannie/Freddie/VA/USDA saved-search emails, if they exist, need accounts. Phase 2, and unverified.

### Gaps
- I did not verify whether HomePath, HomeSteps or VRM offer saved-search email alerts, nor their terms on automated use.
- I did not find any Ginnie Mae REO outlet or FDIC listing feed. FDIC pages were blocked.

## Q4. Foreclosure, sheriff-sale and tax-sale calendars: RSS, iCal or JSON, and vendor terms

### Takeaway
There is **no central feed**. Three free mechanisms exist:
- county GIS layers or open-data tables of sale lists, already catalogued in the earlier note;
- CivicPlus county websites, which expose per-category **RSS and iCal** feeds (a "Foreclosure Auction" RSS feed was confirmed live);
- Texas trustee-sale notices, which statute requires counties to post online (searchable, rarely listable).

The big auction vendors (RealAuction's `realforeclose`/`realtaxdeed`, LienHub, Bid4Assets, GovEase) block bots or hide data behind apps. Some counties are moving sales onto them: Milwaukee mortgage foreclosure sales go to Bid4Assets from 2026-08-03.

### Cited Findings
- **CivicPlus RSS/iCal [LIVE 2026-12-14]:**
  - Wyoming County NY's `RSS.aspx` lists module feeds, including `RSSFeed.aspx?ModID=58&CID=Foreclosure-Auction-49`. It returned a valid RSS channel titled "Wyoming County, NY - Calendar - Foreclosure Auction" with 0 items on the probe date.
  - The site's `iCalendar.aspx` page offers per-category subscriptions (`iCalendar.aspx?catID=..&feed=calendar`). The direct catID URLs returned HTML, not `.ics`, to curl.
  - Sources: [RSS list](https://www.wyomingcountyny.gov/RSS.aspx), [feed](https://www.wyomingcountyny.gov/RSSFeed.aspx?ModID=58&CID=Foreclosure-Auction-49), [iCal page](https://www.wyomingcountyny.gov/iCalendar.aspx)
  - Other counties run the same CivicPlus `Calendar.aspx` pattern, for example [Whiteside County IL](https://whitesidecountyil.gov/Calendar.aspx?EID=804). [SEARCH]
- Most counties instead post PDFs of sale dates (for example Dauphin County PA) or searchable databases (Polk County IA: pending, sold and cancelled sales). — [Dauphin 2023 PDF](https://www.dauphincounty.gov/docs/default-source/courts/court-calendar/2023/2023-Sheriff-Sale-Dates-for-Court-Calendar.pdf), [Polk IA](https://www.polkcountyiowa.gov/county-sheriff/court-services-division/sheriff-s-sales/) [SEARCH]
- **Milwaukee County:** "starting August 3, 2026, all Milwaukee County mortgage foreclosure sales will be held completely online through the Bid4Assets auction platform." — [Milwaukee Sheriff Sales](https://county.milwaukee.gov/EN/Sheriff/Sheriff-Sales) [SEARCH]. The county's ArcGIS `Foreclosed_Parcels` layer is [LIVE] still edited (`dataLastEditDate` 1796360533655 ms) and has capabilities `Query,Extract`. — [layer 25](https://services2.arcgis.com/s1wgJQKbKJihhhaT/arcgis/rest/services/Foreclosed_Parcels/FeatureServer/25)
- **Texas trustee sales:**
  - Notices must be filed with the county clerk and posted at least 21 days before the sale. A county "shall prominently post a notice of sale filed with the county clerk … on the county's Internet website." — summarized in search results citing Tex. Prop. Code § 51.002 [SEARCH]
  - Dallas County posts each notice, searchable by name or address, and "does not produce a list." — [Dallas County Clerk](https://www.dallascounty.org/government/county-clerk/foreclosures.php) [SEARCH]
  - Tarrant routes notices to its Official Records Search. — [Tarrant](https://www.tarrantcountytx.gov/en/county-clerk/real-estate-records/foreclosures.html) [SEARCH]
  - Many small Texas counties post monthly PDFs on CIRA-hosted pages. — [Coleman](https://newtools.cira.state.tx.us/page/coleman.NoticesofForeclosureandTrusteeSales) [SEARCH]
- **Florida:** `realtaxdeed.com` and `*.realforeclose.com` returned HTTP 403 even for `/robots.txt` to non-browser clients. — [realtaxdeed robots](https://www.realtaxdeed.com/robots.txt) [PRIOR]
  - [LIVE 2026-12-14] `realauction.com/robots.txt` and `/terms-of-use` both returned 403.
  - `lienhub.com` serves a Cloudflare challenge. [PRIOR]
  - Hillsborough's clerk publishes a weekly tax-deed spreadsheet (file number and unclaimed surplus only). — [Hillsborough Clerk](https://hillsclerk.com/taxdeeds) [PRIOR]
- **Ohio:** `sheriffsaleauction.ohio.gov` did not respond to my client [LIVE]. Terms not read.
- **Vendor terms:**
  - Municibid's terms prohibit "Scraping, reproducing, republishing…". — [Municibid terms PDF](https://www.municibid.com/Content/documents/Municibid%20Terms%20of%20Use%20Agreement.pdf) [PRIOR]
  - Bid4Assets' terms page renders client-side, so no scraping clause could be confirmed. Bid4Assets appears under Liquidity Services. — [Bid4Assets ToS](https://www.bid4assets.com/pages/public/content/b4a/terms-of-service) [PRIOR]
  - GovDeals robots.txt sets `Crawl-delay: 5` and publishes asset sitemaps. — [GovDeals robots](https://www.govdeals.com/robots.txt) [PRIOR]
  - I could not retrieve Grant Street Group, RealAuction, SRI/Zeus or Tax-Sale.info terms text.
- **Newspaper public-notice sites (foreclosure, sheriff and tax-sale notices):**
  - Iowa's site offers "automatic daily email notifications of their customized results," and manual search needs no registration. — [iowapublicnotices.com](https://iowapublicnotices.com/) [SEARCH]
  - Alabama charges "a low monthly fee" for email notification. — [alabamapublicnotices.com](https://alabamapublicnotices.com) [SEARCH]
  - Alaska charges a yearly fee for keyword alerts. — [MediaPost](https://www.mediapost.com/publications/article/405175/alaska-gets-noticed-volunteer-group-launches-site.html) [SEARCH]
  - USALegalNotice.com links 47 press-association notice sites. — [NNA](https://www.nna.org/newspaper-association-managers-group-launches-nationwide-public-notice-website) [SEARCH]
  - FloridaPublicNotices.com covers all 67 Florida counties. [SEARCH]

### Inferences
- **20/80 move:** sweep county domains for CivicPlus `RSS.aspx` and list feeds whose CID contains Foreclos, Sheriff, Tax-Sale, Tax-Deed, Surplus or Auction. One generic RSS adapter then covers them. **Effort about 1 day. Payoff medium**: these feeds announce sale dates and often link to the list PDF, rarely give parcel rows.
- The ArcGIS and Socrata sale lists in the earlier note are the main structured "new deal" sources. Q5's change gate makes them near-real-time.
- Texas notice postings and newspaper notice sites are rich (they name the borrower, trustee and sale date), but they are search portals or email signups. That makes them phase 2, and terms must be checked site by site.
- Treat RealAuction, LienHub, Bid4Assets and GovEase as off-limits to automation unless written terms say otherwise. Their 403s and challenges show intent.

### Gaps
- No vendor terms text was obtained for RealAuction, Grant Street Group, SRI/Zeus, Tax-Sale.info or Bid4Assets. I cannot quote their anti-scraping clauses. Say "suspected", not "confirmed".
- I don't know how many county sites run CivicPlus with sale-related calendar categories. That needs a sweep.
- I did not verify a Harris County clerk foreclosure-notice page or any Texas county bulk export.

## Q5. Change detection on the open-data portals already polled (Socrata, ArcGIS, CKAN)

### Takeaway
Both platforms expose a **cheap "did anything change?" timestamp**. On Socrata it is `rowsUpdatedAt` in `/api/views/<id>.json` or `data_updated_at` in the Discovery API. On ArcGIS it is `editingInfo.dataLastEditDate` on the layer resource. Poll the timestamp, and only when it moves, pull changed rows: on Socrata with `$where=:updated_at > 'last'`, on ArcGIS with an ID diff. ArcGIS `extractChanges` (true change tracking) was **not enabled on any of the 5 sale or REO services probed**. data.gov's CKAN action API returned 404.

### Cited Findings
- **Socrata system fields:** `:id`, `:created_at` and `:updated_at` are excluded by default. Include them with `$select=:*,*` (SODA 2.1) or `$$exclude_system_fields=false` (2.0). Filter `:updated_at` with `$where` "to get recent updates." **Caveat:** a full replace through the Replace API updates every record, so all rows look changed. DataSync and upserts update only the changed records. — [Socrata system fields](https://dev.socrata.com/docs/system-fields.html) [DOC]
- **Socrata metadata [LIVE 2026-12-14]:**
  - `https://data.cityofnewyork.us/api/views/9rz4-mjek.json` (NYC tax lien sale lists) returned `rowsUpdatedAt` 1764601193 (2025-12-01) and `viewLastModified` 1764601192.
  - The Discovery API `https://api.us.socrata.com/api/catalog/v1?ids=9rz4-mjek` returned `data_updated_at` 2025-12-01T14:59:53Z and `metadata_updated_at` separately.
  - A catalog query for "foreclosure" showed Cincinnati's "Vacant & Foreclosed Property Registration" with `data_updated_at` **2026-12-14T13:05:15Z**, the same day.
  - Sources: [views API](https://data.cityofnewyork.us/api/views/9rz4-mjek.json), [catalog](https://api.us.socrata.com/api/catalog/v1?ids=9rz4-mjek)
- **ArcGIS extractChanges:**
  - Needs the `ChangeTracking` capability. You request changes since a `serverGen`, or use `layerServerGens`; clients below `minServerGen` need a full query.
  - Hosted services "cannot have both the Sync and ChangeTracking capabilities enabled at the same time."
  - Support shows as `extractChangesCapabilities` and `changeTrackingInfo` on the service resource.
  - Enterprise geodatabase services need archiving or branch versioning plus globalids. `updateDefinition` can add it (new at 11.0).
  - Source: [ArcGIS extractChanges](https://developers.arcgis.com/rest/services-reference/enterprise/extract-changes-feature-service/) [DOC]
- **ArcGIS probes [LIVE 2026-12-14]** (service capabilities, extractChangesCapabilities, changeTrackingInfo):
  - HUD SF_REO: `Query,Extract`, none, none.
  - Milwaukee Foreclosed_Parcels: `Query,Extract`, none, none.
  - St. Joseph IN Tax_Sale_Properties_09012026: `Query`, none, none.
  - Lucas OH Forfeited_Land_Sale_2026: `Query,Sync` (syncEnabled true), none, none.
  - Maricopa ParcelLienDelinquent: `Query`, none, none.
  - Layer resources for HUD (layer 0) and Milwaukee (layer 25) both return `editingInfo` with `lastEditDate`, `schemaLastEditDate` and `dataLastEditDate`. Milwaukee layer 25 has no `editFieldsInfo` (no editor-tracking fields).
  - Sources: [HUD](https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/SF_REO/FeatureServer?f=json), [Milwaukee](https://services2.arcgis.com/s1wgJQKbKJihhhaT/arcgis/rest/services/Foreclosed_Parcels/FeatureServer/25?f=json), [St. Joseph](https://services.arcgis.com/OjftlhRHkAABcyiF/arcgis/rest/services/Tax_Sale_Properties_09012026/FeatureServer?f=json), [Lucas](https://services3.arcgis.com/T8dczfwPixv79EgZ/arcgis/rest/services/Forfeited_Land_Sale_2026/FeatureServer?f=json), [Maricopa](https://services.arcgis.com/ykpntM6e3tHvzKRJ/arcgis/rest/services/ParcelLienDelinquent/FeatureServer?f=json)
- **data.gov CKAN [LIVE 2026-12-14]:** `https://catalog.data.gov/api/3/action/package_search?q=foreclosure…` returned **404** `{"message":"Not Found"}`. The classic CKAN action API path no longer answers there.
- **Discovery sources:** the ArcGIS Hub search API and the Socrata Discovery API are free, keyless and covered every sale layer in the earlier sweep. — [Hub search](https://hub.arcgis.com/api/search/v1/collections/all/items?q=tax%20sale), [Socrata catalog](https://api.us.socrata.com/api/catalog/v1?q=tax%20sale) [PRIOR]

### Inferences
- **Generic "change gate" for `arcgis.py` and `socrata.py`:** store the last `dataLastEditDate` or `rowsUpdatedAt` per source. On each poll, make one tiny metadata GET. If the value moved:
  - ArcGIS: `query?where=1=1&returnIdsOnly=true` and diff OBJECTIDs. Fetch new IDs, and refetch all rows only if edits may be in place. Where `editFieldsInfo` exists, filter on the edit-date field instead.
  - Socrata: `$where=:updated_at > '<last>'`, with a full reload when the count equals the row count (the full-replace case).
  - **Effort about 4–8 h total. Payoff high:** every existing tax-sale, forfeited-land, land-bank and REO list becomes a "new deal" feed at about one request per source per poll, and it feeds `equity.watch`.
- `extractChanges` is not worth building now: none of the probed sale services supports it. Lucas's `Sync` capability (replicas) is heavier than an ID diff for a 43-row list.
- Schedule Hub and Socrata discovery queries (for example "tax sale 2027", "sheriff sale") weekly to catch newly published lists. Effort about 2 h.

### Gaps
- I did not test whether county ArcGIS services that edit rows in place (rather than truncate and append) keep OBJECTIDs stable. That matters for the ID diff.
- I did not confirm the replacement for the data.gov CKAN API.
- Socrata's per-dataset "notify me of updates" email feature (needs a login) was not checked.

## Q6. State court e-notification open to the public (not only attorneys of record)

### Takeaway
Free public case alerts exist, but are **per case, by email, behind a registration**:
- New York **eTrack**: Supreme Court civil cases in all 62 counties plus local civil and criminal courts.
- Missouri Case.net **"Track This Case"**: nightly email or text; signup uses a verification-characters box.
- Pennsylvania UJS portal subscriptions: per docket, need a portal account.

No free state system found offers new-case or party-name alerts. Texas re:SearchTX has case, party and "new cases by type and county" alerts, but **paid**. Wisconsin's CCAP/WCCA REST access is a paid subscription. Oklahoma OSCN offers only appellate-opinion notifications.

### Cited Findings
- **New York eTrack:** "a case tracking service which enables you to track active Civil Supreme Court cases from all 62 counties of New York State, and cases from all currently available Local Civil and Criminal Courts." It sends email updates and appearance reminders, with "no charge for this service," and needs its own eTrack account (not NYSCEF). — [NY County Supreme Civil technology](https://www.nycourts.gov/courts/new-york-county-supreme-court-civil-term/courthouse-technology), [How do I track a case](https://nycourts.gov/howdoi/fileortrackcase.shtml) [SEARCH]
- **Missouri Track This Case:**
  - Email, and optional text, "when a docket entry is made or updated on a case." Permanent since 2016.
  - Notices go out each evening for updates made before 5 p.m.
  - Signup is per case: search by case number or litigant name, click "Track This Case," fill in the verification box, then confirm by email.
  - Notifications are "not considered official court notices."
  - Sources: [MO courts TTC](https://www.courts.mo.gov/page.jsp?id=87154), [Public Defender guide](https://publicdefender.mo.gov/how-to-check-court-dates/), [text expansion](https://www2.courts.mo.gov/page.jsp?id=112233) [SEARCH]. The courts page returned 403 to my fetch.
- **Pennsylvania UJS:**
  - Subscriptions are "on a case-by-case basis" by docket number. Notifications go to the email on the UJS Web Portal account.
  - Docket sheets need no account.
  - The help material doesn't say whether purely public users (no PACFile role) can subscribe.
  - Sources: [Subscribe to Case Notifications PDF](https://ujswebportalhelp.pacourts.us/Resources/PDF%20Documents/Subscribe%20to%20Case%20Notifications.pdf), [UJS Public Web Portal PDF](https://ujswebportalhelp.pacourts.us/Resources/PDF%20Documents/UJS%20Public%20Web%20Portal.pdf) [SEARCH]
- **Texas re:SearchTX:**
  - Case Alerts (new filing or hearing), Party Alerts (a party, attorney or judge appears in a new case), and search alerts for new cases by case type and county.
  - The FAQ says these "require a paid subscription."
  - Sources: [landing](https://research.txcourts.gov/CourtRecordsSearch/Assets/site/landing/TX_landing_09272019.html), [FAQ](https://research.txcourts.gov/CourtRecordsSearch/Assets/site/faq/TX_faq_Jan_1_2022.html), [track new cases](https://research.txcourts.gov/CourtRecordsSearch/Assets/site/gameChangers/trackNewCasesInYourPracticeAreas.html) [SEARCH]
- **Wisconsin WCCA:**
  - REST access needs "an authorized eCourts account… by signing an agreement with CCAP and paying in full for an annual subscription." — [WCCA REST help](https://wcca.wicourts.gov/rest-help.html) [SEARCH]
  - The 2010 agreement listed a $5,000/year fee ($500 month-to-month). This is dated, and the 2022 agreement forms exist. — [paid agreement PDF](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf) [SEARCH]
- **Oklahoma OSCN:** only an "Appellate Opinion Notification Sign Up" was found; no trial-court docket watch. — [TU OSCN guide](https://mlic.utulsa.libguides.com/OSCNguide) [SEARCH]
- **Ohio:** the Supreme Court of Ohio promoted "Case Activity Notification" for Supreme Court cases in March 2026, which is appellate only. — [Court News Ohio](https://courtnewsohio.gov/happening/2026/CaseActivity_032426.asp) [SEARCH]
- **Florida clerks:** I found no statewide free public case-event alert, beyond the property alerts in Q2.

### Inferences
- These help after a lead is found: track a known judgment or foreclosure case of a watched debtor, then route the emails to the same mailbox parser as Q2. They don't find new cases. Signups must be manual (accounts or CAPTCHA-style verification). **Effort**: about 1 day for parsers once the mailbox exists. **Payoff medium** for active collections (hearing dates, satisfactions, bankruptcy stays).
- For **new-case discovery in state courts**, the free routes are still bulk or open-data judgment sources (see earlier notes) plus the Q5 change gate. re:SearchTX party and search alerts are the strongest paid option for Texas.

### Gaps
- I did not confirm whether eTrack can track by party name, or only by index number or attorney.
- I didn't check Florida county-clerk case alert programs, Arizona eAccess, Maryland Case Search alerts, Minnesota MCRO or Ohio county clerks (beyond the Supreme Court). Current re:SearchTX prices were not found.

## Q7. Federal feeds that signal new judgments, liens or forfeitures

### Takeaway
Beyond PACER/ECF RSS (already used) and CourtListener (Q1), the only free federal *feeds* found are Federal Register RSS feeds for saved searches (BLM "notice of realty action" land sales, Title V surplus property, forfeiture notices) and the GSA Auctions API. No free federal feed signals new federal tax liens or Treasury offsets. Federal tax liens are recorded locally, so county recorder alerts (Q2) are the route.

### Cited Findings
- **Federal Register RSS [LIVE 2026-12-14]:**
  - `https://www.federalregister.gov/api/v1/documents.rss?conditions[term]="notice of realty action"&order=newest` returned HTTP 200 `application/rss+xml` (channel dated 2026-12-03).
  - `https://www.federalregister.gov/api/v1/public-inspection-documents.rss` returned 200 (pre-publication documents, dated 2026-12-14).
  - The site also offers email and RSS subscriptions for any search, agency or public-inspection filing ("Notify when Filed on Public Inspection"). That description is from 2016 archived pages.
  - Sources: [FR RSS query](https://www.federalregister.gov/api/v1/documents.rss?conditions%5Bterm%5D=%22notice+of+realty+action%22&order=newest), [PI RSS](https://www.federalregister.gov/api/v1/public-inspection-documents.rss), [archived subscription help](https://webarchive.library.unt.edu/web/20161103051145/https://www.federalregister.gov/reader-aids/using-federalregister-gov/subscription-options-and-managing-your-subscriptions)
- An earlier probe found 1,594 FR documents matching "notice of realty action" and 1,234 matching "assist the homeless" (Title V excess federal property). — [FR API](https://www.federalregister.gov/api/v1/documents.json?conditions%5Bterm%5D=%22notice%20of%20realty%20action%22&per_page=3&order=newest) [PRIOR]
- **GSA Auctions API:** see Q3 (952 lots; IRS-seized personal property appears there). [LIVE]
- **Treasury forfeited real property:** static page with no feed (Q3). [LIVE]

### Inferences
- The repo already calls the FR API, so RSS adds only convenience. Adding saved queries ("notice of realty action", "forfeiture" with real-property terms, Title V) to the existing adapter takes **about 1 h. Payoff low-medium.**
- SAM.gov exclusions and Treasury Offset are not land or court records. I found nothing that makes them a judgment-lien signal.

### Gaps
- I did not research the SAM.gov Exclusions API's terms or limits, nor any DOJ, USMS or CATS forfeiture feed. I found no public source for new federal tax lien filings (NFTLs are filed with county recorders or secretaries of state; I didn't fetch IRS documentation for that).

## Q8. Open-source and free glue that turns polls and emails into webhooks

### Takeaway
For sources with no feed (Treasury realprop, CivicPlus pages without RSS, county sale-list pages), the self-hosted, free **changedetection.io** watches pages and sends notifications through **Apprise**, including a generic JSON webhook (`json://host/path`), with Jinja2 templates. It fits "no AI in the runtime" if only its diff/notify features are used. Run it outside the repo's runtime or treat it as an operator tool, and respect each site's robots and terms.

### Cited Findings
- changedetection.io: free for self-hosted installs, no registration required. Docker image `dgtlmoon/changedetection.io`, pip package. Notifications through the Apprise library (80+ services), including a custom webhook `json://your-server.com/webhook`, with Jinja2-templated title and body. — [quickstart](https://www.mintlify.com/dgtlmoon/changedetection.io/quickstart), [PyPI](https://pypi.org/p/changedetection.io), [Cloudron docs](https://docs.cloudron.io/apps/changedetection) [SEARCH]
- Commercial page-monitor services (for example pagecrawl.io) and Apify scraper "actors" exist for county auction calendars, HUD Home Store and Bid4Assets. They are third-party scrapers, and some target sites whose robots disallow crawling. — [pagecrawl blog](https://pagecrawl.io/blog/foreclosure-auction-calendar-monitoring), [Apify HUD scraper](https://apify.com/solidcode/hudhomestore-scraper), [Apify Bid4Assets scraper](https://apify.com/crawlerbros/bid4assets-scraper) [SEARCH]

### Inferences
- The repo's own deterministic pollers (ArcGIS, Socrata, RSS) are better than an external monitor wherever structured data exists. changedetection.io is for the long tail of HTML pages. **Effort about 2–4 h** to deploy plus a few minutes per watch. **Payoff low-medium.**
- An "email in, event out" bridge (IMAP poll plus per-sender regex parsers) is the shared piece for Q2 and Q6. Write it once inside the repo so alerts land in `equity.watch` with citations to the source document.
- **AI flag:** I could not verify whether recent changedetection.io releases ship optional LLM features. If they do, keep them disabled. PropertyRadar markets an AI product ("Radar AI"). Apify-hosted scrapers are outside the repo and outside its rules.

### Gaps
- I did not verify changedetection.io's license text or whether it includes any LLM features.

## Q9. Ranked inventory (payoff ÷ effort), phase 2 and phase 3 lists

### Takeaway
Start with the change gate on existing ArcGIS and Socrata sale lists, then CourtListener RECAP Atom feeds. Both are free, keyless, poll-based and take hours. Next come CourtListener alerts and webhooks (small free quota) and a CivicPlus RSS sweep. The highest-payoff push source, recorder fraud-alert emails, is phase 2: free, but registration-based, manual and purpose-limited. All effort and payoff ratings below are inferences.

### Cited Findings
Phase 1: free, no login, no scraping. Ranked by my payoff ÷ effort estimate.

| # | Mechanism | Delivers | Push/poll | Format | Coverage | Cost / limits | Terms | Effort | Payoff |
|---|---|---|---|---|---|---|---|---|---|
| 1 | ArcGIS `editingInfo.dataLastEditDate` gate + OBJECTID diff ([doc](https://developers.arcgis.com/rest/services-reference/enterprise/extract-changes-feature-service/); LIVE probes Q5) | New or changed rows on county tax-sale, forfeited-land, foreclosed-parcel, land-bank and HUD REO layers | Poll (1 tiny GET) | JSON | Every county that publishes a layer | Free, no key | Per layer `licenseInfo`; the probed ones had none restrictive | 4–8 h (shared with #2) | High |
| 2 | Socrata `rowsUpdatedAt` / `data_updated_at` gate + `$where=:updated_at>` ([doc](https://dev.socrata.com/docs/system-fields.html)) | New or changed rows on city and county sale, lien and land-bank tables | Poll | JSON | Socrata portals | Free; app token optional | Per dataset license | Shared with #1 | High |
| 3 | CourtListener RECAP Atom search feed `/feed/search/?type=r&court=..&q=..` (LIVE) | New federal filings matching a phrase or party (judgments, writs, foreclosures) | Poll | Atom | Federal courts in RECAP | Free, no token; 20 newest per feed | Not published; robots unreadable | 2–4 h | Medium-high |
| 4 | CourtListener search and docket alerts + webhooks ([doc](https://wiki.free.law/c/courtlistener/help/api/webhooks/about)) | Real-time JSON of new matching cases or filings, or new entries in followed dockets | **Push (webhook)** | JSON | Federal | Free: 5 daily search alerts, 5 (+10) docket alerts; >30 hits/day rejected; API 125 req/day default | FLP "may charge" orgs for webhooks; commercial monitoring watched | 1–2 days | Medium |
| 5 | CivicPlus `RSS.aspx` / `iCalendar.aspx` sweep (LIVE Wyoming Co NY) | Sale-date calendar items, news, documents | Poll | RSS / iCal | Counties on CivicPlus (count unknown) | Free | Public RSS | About 1 day | Medium (uncertain) |
| 6 | Federal Register saved-search RSS (LIVE) | BLM land sales, Title V surplus, forfeiture notices | Poll | RSS | National | Free | Public | About 1 h (existing adapter) | Low-medium |
| 7 | Hub and Socrata discovery queries on a schedule ([PRIOR](https://hub.arcgis.com/api/search/v1/collections/all/items?q=tax%20sale)) | Newly published sale lists | Poll | JSON | National | Free | Public | About 2 h | Medium |
| 8 | GSA Auctions API (LIVE) | Federal surplus lots (about 0 real estate) | Poll | JSON | National | Free api.data.gov key | api.data.gov terms | 2–3 h | Low |
| 9 | changedetection.io on Treasury realprop and similar static pages ([docs](https://www.mintlify.com/dgtlmoon/changedetection.io/quickstart)) | Page diffs, sent as a webhook | Push from a self-hosted poller | JSON webhook | Per page | Free, self-hosted | Each target's robots and terms | 2–4 h | Low-medium |

**Phase 2:** free, but needs a login or registration, manual signup, scraping of a search portal, or a records request.

| Mechanism | Delivers | How | Notes |
|---|---|---|---|
| County recorder property-fraud alerts: Florida all 67 counties ([FL Bar](https://www.floridabar.org/the-florida-bar-news/clerks-say-free-property-alerts-now-available-in-all-67-counties/)), Fidlar PFA ([Fidlar](https://fidlar.com/PropertyFraudAlert.aspx)), Multnomah ([PRAS](https://multco.us/info/property-recording-alert-service-pras)), Pima, Fresno (name or APN), Denver (Kofile), Alachua, Washoe and others | Email, phone or SMS when a document is recorded under a watched name | Manual per-county signup; mailbox plus parser | Highest payoff per debtor. Built for own-name protection; confirm each county's terms before watching third-party names; some counties charge per name (Knox IN); exact-spelling match |
| NY eTrack ([NY courts](https://www.nycourts.gov/courts/new-york-county-supreme-court-civil-term/courthouse-technology)) | Email updates on tracked Supreme civil and local cases, all 62 counties | Free account; per case | Tracks known cases only |
| Missouri Case.net Track This Case ([MO](https://www.courts.mo.gov/page.jsp?id=87154)) | Nightly email or text on docket entries | Per case; verification box at signup | Manual only; not official notice |
| PA UJS case subscriptions ([UJS PDF](https://ujswebportalhelp.pacourts.us/Resources/PDF%20Documents/Subscribe%20to%20Case%20Notifications.pdf)) | Email on case actions | Portal account; per docket | Public-user eligibility unclear |
| @recap.email ([free.law](https://free.law/2022/08/26/personal-recap-dot-email-addresses/)) | NEF-driven RECAP documents plus docket-alert webhooks | Needs PACER notification recipient status (party or counsel) | Free |
| Newspaper public-notice alerts (Iowa daily email [iowapublicnotices.com](https://iowapublicnotices.com/); Utah RSS and email [utah.gov/pmn](https://www.utah.gov/pmn/learn.html)) | Foreclosure, sheriff and tax-sale notices matching a saved search | Registration | Terms on automated use not read |
| Texas trustee-sale notice postings (Dallas [clerk](https://www.dallascounty.org/government/county-clerk/foreclosures.php), Tarrant official records, CIRA-hosted county PDFs) | Notices of sale, 21+ days before the sale | Search portal or PDFs | Portal scraping, so check terms per county |
| HomePath, HomeSteps, VRM, USDA saved searches | REO listing alerts (unverified) | Accounts | HomeSteps disallows `/search/` |

**Phase 3:** paid, for reference.

| Product | What | Source |
|---|---|---|
| CourtListener membership | $10–$100/month: 5–50 real-time and 10–100 daily RECAP alerts, unlimited docket alerts, higher API limits; commercial and webhook agreements | [free.law 2025](https://free.law/2025/06/18/recap-search-alerts-for-pacer/), [v4 overview](https://wiki.free.law/c/courtlistener/help/api/rest/v4/overview) |
| re:SearchTX paid tier | Case, party and new-case alerts across Texas counties | [FAQ](https://research.txcourts.gov/CourtRecordsSearch/Assets/site/faq/TX_faq_Jan_1_2022.html) |
| WCCA REST subscription (WI) | Bulk and REST circuit-court data; $5,000/year in the 2010 agreement | [WCCA REST](https://wcca.wicourts.gov/rest-help.html) |
| PropertyRadar | List automations that send **webhooks** on new pre-foreclosures, auctions and REOs; API included with Solo, Team and Business plans; markets an AI product | [webhooks help](https://help.propertyradar.com/en/articles/7117007-working-with-webhooks), [API](https://propertyradar.com/features/api), [ForeclosureRadar](https://www.propertyradar.com/foreclosureradar) |
| Docket Alarm | Paid docket alerts | [pricing](https://www.docketalarm.com/pricing) [SEARCH] |
| Alabama and Alaska public-notice alerts | Keyword email alerts, by monthly or yearly fee | Q4 sources |

### Inferences
- Answer to "any 20/80 open-source or free things that send webhooks of new deals?": not directly. The free real-time webhook source is CourtListener (federal, small free quota, fees possible for organizations). The practical 20/80 is to build the platform's own push:
  1. a change gate on the ArcGIS and Socrata sale lists already polled;
  2. CourtListener Atom feeds;
  3. one mailbox parser for recorder and court alert emails;
  4. optionally changedetection.io for HTML-only pages.

  Then emit webhooks from `equity.watch`.
- The paid PropertyRadar webhooks are the closest commercial match to "webhooks of new deals", but the product has AI features and its data can't enter the runtime without a license review.

### Gaps
- How many CivicPlus county sites have sale-related feeds, and how many counties have recorder alert programs nationally, are both unmeasured. Each needs a sweep.
- No vendor anti-scraping clauses were quoted (RealAuction, Grant Street, SRI, Tax-Sale.info, Bid4Assets). They are suspected from 403s and challenges, not confirmed from terms text.
