# Access rulings for record sources

Owner decisions on how the loaders may reach county and court sites, and the questions still
open. Each adapter config repeats the ruling it relies on in its `terms:` block
(`owner_decision:`), and the source survey behind these rulings is
`reports/Nationwide recorder and judgment sweep.md`.

## Rulings

| Date | Ruling | Applies to |
|---|---|---|
| 2026-12-09 | Build under a site's "personal or informational use" terms when nothing in them forbids automated access. | `ut.utah.recorder_index` |
| 2026-12-11 | Search-form postbacks (an ordinary form POST, no account) and disclaimer click-throughs (accepting a page of terms with a button, no login) are allowed. | Every recorder and court search adapter added on or after this date |
| 2026-12-11 | New recorder sources load 10 years of history: `first_day: 2016-12-11`. | Every new recorder index (`ut.utah.recorder_index` started at 2016-12-10 under the 2026-12-10 ruling) |
| 2026-12-15 | A bare copyright footer ("Copyright ... All rights reserved") is not a bar. Terms that ban automated access, scraping, data mining or mass downloading still are. | `nj.union.recorder_index`, `or.ossa.sheriff_sales`, Nebraska Deeds Online |
| 2026-12-15 | Utah County's recorder index starts at 2014-01-01 (`first_day: 2014-01-01`), replacing its 2016-12-10 start. | `ut.utah.recorder_index` |
| 2026-12-15 | A disclaimer that limits how the records may be used, without banning automated access, does not stop a source: Reno KS (a K.S.A. 45-220(c)(2) certification that names and addresses will not be used to sell property or services to the people listed) and Shelby AL ("a valid reason"; no "improperly selling this information, harassment") are loaded. The business's use must keep to such a clause. | `ks.reno.recorder_index`, `al.shelby.recorder_index` |
| 2026-12-17 | A robots.txt group that names Claude crawlers is a bar only where it disallows the paths used. A group that keeps them off other pages (CMS, calendar, RSS) is not; the `*` group and its Crawl-delay still apply. | `ca.modoc.recorder_index` (its county robots.txt names ClaudeBot, GPTBot and others for CMS paths only; loaded 10 s apart) |
| 2026-12-17 | Larimer County CO's frequent-user agreement: skipped for now, to be signed later. The source stays `enabled: false` until it is signed; it is not read anonymously in the meantime. | `co.larimer.recorder_index` |
| 2026-12-17 | Bot management that serves no challenge is not a bar. **USLandRecords / Neumo i2:** allowed although every host sets Cloudflare Bot Management cookies, so long as no challenge is served; keep cookies the way any client would. If a challenge appears (Turnstile, a "Just a moment" page, a JavaScript check), stop and raise it; never solve one. **Compiled Technologies IDX:** allowed although each page fingerprints the browser and posts a hash to `Default.aspx/setsession`; send one fixed synthetic value derived from the declared user agent (its SHA-256), never a real browser's fingerprint, never rotated or randomized, and keep the project's user agent on every request. The ruling lifts no other gate: each office's terms, robots.txt, logins and CAPTCHAs still apply. | `oh.*` and `wv.*` `recorder_index` on platform `compiled_idx`; i2 not built (below) |
| 2026-12-22 | Owner ruling ("Allow all 10"): Texas Land Records' clause "You agree not to access the Service by any means other than through the interface that is provided" is not a bar to posting the site's own search forms over plain HTTP; Volusia FL's disclaimer against "reproducing, publishing on-line, selling, reselling or otherwise disseminating data ... except as permitted by law" is not a bar to loading its index into the private lake; Atascosa TX (Harris Recording Solutions / Aumentum) may get its own adapter. Every other gate still applies (robots.txt, CAPTCHA, challenge, login). | Texas Land Records (Angelina, Live Oak, Marion, Robertson, Rusk, San Augustine, San Jacinto, Val Verde TX), `fl.volusia`, `tx.atascosa` |
| 2026-12-22 | Owner ruling: free **guest sessions** are allowed (a "guest" / "public" sign-in with no password, no account to create, no payment and no CAPTCHA) where no terms ban automated access, scraping or data mining. Keep the session cookies as any client would. Accounts, passwords, shared credentials and paid logins stay out. | Kofile CountyFusion, SearchIQS, Tyler EagleWeb guest search and other guest-only searches checked on or after this date |
| 2026-12-28 | "any data we hold that is againist terms and services pause the adapter": a loaded source whose site's terms bar the use is **paused**, not deleted. It goes in `config/refresh.yaml` `held` with the term beside it, and stays there when other holds end. | See the table below |
| 2026-12-31 | Owner holds ("hold 11 and yes to everything else"), until he decides: the 21 court RSS feeds whose CM/ECF front page says the system is for official court business only; the Southern District of Texas feed, whose front page answered with a challenge; and the South Carolina delinquent tax, tax sale and foreclosure sale lists, until a lawyer reads S.C. Code § 30-2-50. Holds, not readings of a bar; Esri's terms (item 11) stay an open question. | `config/paused_sources.yaml` (21 `us.<court>.rss`, `us.txsd.rss`, 34 `sc.*` lists) |

### Paused: stored, not read again

| Source | Site | The term |
|---|---|---|
| `in.county_sites.tax_sales`: Carroll, Cass, Crawford, Grant, Harrison, Noble, Randolph | `www.in.gov`, `secure.in.gov` | https://www.in.gov/core/terms_of_use.html: personal use only; no reproduction or storage in a retrieval system without written permission |
| `in.county_sites.tax_sales`: Kosciusko, Whitley | `www.kosciusko.in.gov`, `www.whitleycounty.in.gov` | "for noncommercial, personal use only" |
| `in.grant.sheriff_sales`, `in.morgan.sheriff_sales` | `www.in.gov` | the same Indiana terms of use |
| `ca.san_luis_obispo.defaulted_tax` | `www.slocounty.ca.gov` | Conditions of Use: "noncommercial use of the general public". It has no refresh rule, so nothing reads it |

The other seven counties of `in.county_sites.tax_sales` are on sites without such a term, but share its
stored parts, so the whole source is held.

Adapters still refuse to plan while `first_day` is null, so a source without an owner date never
fetches history by default.

## Still not allowed

These stay out under every ruling above. An adapter that meets one raises (`AccessBlocked`,
`ChallengeError` or the platform's equivalent) and does not retry:

- Logins of any kind: free or shared accounts, passwords and registered-user searches. Free
  guest sessions are allowed under the 2026-12-22 ruling above.
- CAPTCHAs of any kind (reCAPTCHA v2 or v3, hCaptcha, Turnstile), whether or not a person could
  pass them. One exception, by the 2026-12-22 ruling above: the link-click script on the WA
  Digital Archives results tables.
- Bot walls: Cloudflare, Akamai, F5 and Incapsula challenges or blocks.
- robots.txt that disallows the paths used, including a group naming Claude crawlers that
  disallows them (2026-12-17 ruling above).
- Disclaimers or terms that ban automated access, scraping, data mining or mass downloading.
- `gis.districtiii.org` (Planning & Development District III, the South Dakota counties' map
  server): its Terms of Use (`/DOCS/Disclaimer.pdf`, "Last updated Dec 2026", linked from the
  Hughes County viewer, read 2026-12-24) bar scripts and bulk queries of its map services, any
  for-profit use and any copying without written permission. Its parcel layers carry 8 to 12
  past sales each; not to be read, and no adapter for it should be merged or refreshed.
- OCR of scanned images (an ML model under the no-AI rule).

## Open questions for the owner

Each is a `TODO(Brandon)` in the config or a source held out of the build.

- **Statutory redistribution limits.** Three Virginia circuit clerks on Tyler Self-Service
  (Hanover, Rockingham, Harrisonburg) pass every technical check; Rockingham's disclaimer cites
  Va. Code 17.1-293 (data "is not to be sold or posted on any other website or in any way
  redistributed to any third party").
- **USLandRecords / Neumo i2 now serves a challenge.** Under the 2026-12-17 ruling the build
  stops at a challenge. Re-probed 2026-12-17 (one request per host, five hosts: `i2b` RI, `i2e`
  Gloucester NJ, `i2g` Kent DE, `i2i` Bandera TX, `i2j` Upton TX): every `Default.aspx` answered
  HTTP 403 with a Cloudflare `<title>Just a moment...</title>` page and set `__cf_bm`, and each
  robots.txt is now Cloudflare's managed file, which disallows ClaudeBot, GPTBot and other named
  crawlers by name. Not built, not retried. Whether TexasLandRecords.com's terms ("by any means
  other than through the interface") govern the Texas i2 hosts stays open, but is moot while
  the challenge is served.
- **Compiled Technologies IDX hosts held out.** Not built under the 2026-12-17 ruling because
  another gate applies: robots.txt disallows the search (Barbour, Calhoun, McDowell, Morgan,
  Upshur, Wyoming WV); login (Hampshire, Kanawha, Mercer, Raleigh WV); paid subscription
  (Berkeley WV); no recording-date search offered (Monroe, Wetzel WV, and Harrison and
  Monongalia WV behind a reCAPTCHA slider). Gallia OH was held here for Cloudflare; rechecked
  2026-12-24 it serves no challenge (robots.txt 404), so it is built under the "serves no
  challenge" ruling above and stops if one appears.
- **Judgment liens in Ohio and West Virginia.** The IDX indexes carry judgment types
  (WV: JUDGMENT, JUDGEMENT, JUDGMENT NO FEE, STATE JUDGEMENTS, JUDG/LN, ABSTRACT OF EXECUTION,
  EXECUTION, EXECUTION LIEN, IRS JUDGMNT, JUDGEMENT ORDER; Meigs OH: JUDGMENT, JUDGE ENTRY,
  JUDGE RELEASE). They load as court orders, abstracts and executions with neutral party roles;
  no `config/judgment_filings.yaml` entry was added for OH until the owner says which of them is
  a judgment lien on real property. West Virginia: owner decision 2026-12-23, count every
  recorded judgment, each labelled by its exact type and "unclear" where the record does not say
  (`config/judgment_classes.yaml`).
- **Statutory list certifications.** Douglas County KS asks the user to certify under K.S.A.
  45-220(c)(2) that name and address lists will not be used to sell or offer anything to the
  people listed. Indiana's 2026 HEA 1360 and the Indiana Rules on Access to Court Records apply to
  `in.hamilton.judgment_dockets` and have not been reviewed.
- **Third-party republications of housing records** (Bexar TX evictions, Alaska eviction
  filings).
- **State law on commercial use of public-record lists** (Washington RCW 42.56.070(8) for the WA
  Digital Archives).
- **Writing for permission or buying bulk data** where terms ban robots but offer a paid or written
  route (Indiana statewide judgments, Erie County NY table index from early 2027).
- **Terms that could not be read.** Contra Costa County CA's index
  (`crsecurepayment.com/RW/`, titled the Clerk-Recorder's Official Records Index) shows no
  disclaimer and no robots.txt, but the county's own site (`contracostavote.gov`) answers with
  an AWS WAF challenge, so its web terms were not read (2026-12-17). Held out
  (`enabled: false`) until the owner reads them in a browser and confirms the index host.
- **Browser-side field encryption.** Polk County FL BrowserView (`encryptData "1"`) accepts a
  search only with its fields RSA-encrypted by the page's script (JSEncrypt, 2026-12-17). No
  login or CAPTCHA; not built until the owner says whether this counts as an anti-automation
  measure.

## Rechecked since the sweep

- **Bergen County NJ BrowserView** (`bclrs.co.bergen.nj.us/BrowserView/`): not built. Its
  `api/search/clientinfo` read 2026-12-15 has `useRecaptchaV3: 1`, `enableServerRecaptcha: 1`
  and `maxSearchCountBeforeExpired: 5` (a reCAPTCHA v3 check after five searches); the sweep saw
  reCAPTCHA off on 2026-12-11. robots.txt is 404. The generic BrowserView adapter
  (`src/equity/adapters/newvision_browserview.py`) raises on these flags, so a Bergen config
  would refuse every run until the county turns them off.
- **Bay and St. Johns FL LandmarkWeb** (`records2.baycoclerk.com/Recording`,
  `apps.stjohnsclerk.com/Landmark`): not built. Both disclaimers are warranty and liability text
  only, and neither robots.txt bars the search (Bay 404; St. Johns' redirects to the clerk site,
  which disallows WordPress admin and a bot-trap path). But the record-date search page, read
  2026-12-15 after the disclaimer, loads reCAPTCHA: Bay `ReCaptchaSiteKeyV3Active = 'True'` with
  `api.js?render=<key>`, St. Johns a reCAPTCHA v2 widget with a real `data-sitekey` on every
  search form (as `src/equity/adapters/landmarkweb.py` recorded on 2026-12-11).
- **Pecos and Upshur TX Tyler Self-Service**: not built. Their disclaimer pages now load
  reCAPTCHA (`recaptcha/api.js`, a `g-recaptcha` widget and `data-sitekey`, read 2026-12-15); the
  sweep listed both among the no-CAPTCHA Tyler hosts.
- **Rankin County MS DuProcess** (`www2.rankincounty.org/DUPROCESSWEBINQUIRY`): not built. Its
  robots.txt answered HTTP 500 on 2026-12-15; RFC 9309 treats an unreachable robots.txt as
  "disallow all", and `PoliteClient` refuses. Recheck before any build.
- **Sarpy County NE**: the Register of Deeds moved to Tyler Self-Service
  (`sarpycountyne-web.tylerhost.net/web/`; robots 404; indemnity-only disclaimer; no CAPTCHA on
  the disclaimer, 2026-12-15), but its anonymous menu is empty ("No menu items are set") and
  every `search/DOCSEARCH...` address redirects to the home page: search appears to need an
  account, so it is not built. The old RODLookup (`apps.sarpy.gov/RODLookup/`) still answers
  but is now titled "Historical" and reads "Indexed Thru: 3/11/2026": a closed archive (Daily
  Filings postback after a "Continue" click). Building it would load history only.
  Rechecked 2026-12-18: every page carries a ~460 KB ViewState (the subdivision list), so each
  postback sends and receives about 1 MB; a Daily Filings postback with the Infragistics date
  pickers' client state written by hand answered the unchanged search page. Held: reading it
  needs the date picker's request traced in a browser, for history to 2026-03-11 only (owner's
  call).
- **Sacramento Superior Court (CA) dockets**: not built. Civil, probate and small-claims cases
  moved from the Public Case Access System to a Journal Technologies portal
  (`prod-portal-sacramento-ca.journaltech.com/public-portal/`), whose Terms of Use read "To
  perform a search, you must have an online account" and whose searches (including "Public
  Reports (Filings) Search", by filing date and case type, 5-day window) redirect to a login
  with a math CAPTCHA; the terms add "Automated data mining above a Court determined threshold
  is not an activity that is supported by this system". The old system's "Historical" filing-
  date search covers civil cases filed 1936-1995 only and loads reCAPTCHA (read 2026-12-15).
- **Iowa Courts Online** (`www.iowacourts.state.ia.us/ESAWebApp`): not built. The anonymous
  statewide trial-court search takes a name, case ID or citation only (no filing-date search)
  and carries a reCAPTCHA v2 widget; Advanced Case Search redirects to a login (2026-12-15). The
  court's main site (`www.iowacourts.gov`) serves a Cloudflare-managed robots.txt that disallows
  ClaudeBot, anthropic-ai and Claude-Web.
- **Fort Bend, Kimble, Polk and Washington TX Tyler Self-Service** (`<county>countytx-web.tylerhost.net`,
  search `DOCSEARCH144S1`): not built. robots.txt is 404, no CAPTCHA, and the disclaimers are
  indemnity text only, but none holds a usable real-property index (2026-12-15, 5-year
  recording-date searches, the site's maximum range): Fort Bend holds 52 documents, all
  recorded 2026-08-20 to 2026-12-04 under placeholder names (a test instance); Kimble holds 2
  deeds and Polk 2 placeholder documents; Washington holds only assumed names and their
  withdrawals. Weekday date searches return 0 at all four, while the same flow returns results
  for Taylor. Their real-property indexes are on some other platform, not yet looked for.
