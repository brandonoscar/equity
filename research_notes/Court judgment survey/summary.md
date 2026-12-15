# Court money-judgment survey: summary (2026-12-07)

Scope: the 48 jurisdictions with no court money-judgment source in docs/gaps.md (all but FL, IA, TX).
Regional notes in this folder have the URLs, robots.txt lines, terms quotes and live checks.

## Result

No state outside FL, IA and TX publishes a free, no-login, automation-permitted bulk list of court
money judgments. Statewide portals are behind CAPTCHAs, logins or bot walls, are disallowed by
robots.txt, or have terms / court rules that bar bulk or commercial use. Bulk products are sold.

What can be loaded is court-ordered sale lists (sheriff / commissioner sales under a judgment or
decree) and a few filing lists. Most of those were already loaded (46 sheriff-sale configs).

Added this round: `co.larimer.sheriff_sales` (CivilView, countyId=48).

## Per state

| State | Verdict | Best free route | Paid / request route |
|---|---|---|---|
| AK | filings only | court's 7-day general civil filings PDF (names, no amounts); terms page unread (bot wall) | |
| AL | blocked | | Alacourt per search |
| AR | blocked | Pulaski CivilView sales (0 open); case-search API denies anonymous calls (403, explicit deny) | AO 19 bulk request to AOC |
| AZ | weak | Maricopa sheriff CivilView (empty today) | Maricopa Justice Courts $33/month file + agreement |
| CA | weak | San Bernardino sheriff sales (scanned PDFs) | Fresno $70/month; LA account |
| CO | sale lists | Douglas, Larimer sheriff sales (loaded); statewide hearing calendar CSV (future only; owner question on CJD 05-01) | vendors |
| CT | recorded liens only | robots.txt disallows court lookups | |
| DC | blocked | WAF CAPTCHA | data request + use agreement |
| DE | blocked | judgment search needs a surname; terms ban commercial use | |
| GA | blocked | GSCCCA paid, bot ban | GSCCCA $14.95-29.95/month |
| HI | blocked | CAPTCHA | written request |
| ID | sale lists | Canyon sheriff sales (loaded) | |
| IL | blocked | Cook terms ban commercial use; WAF | GAO 02-03 request |
| IN | sale lists | Grant, Morgan sheriff sales (loaded) | IOCS bulk per case + agreement |
| KS | sale lists | Shawnee sheriff sales (loaded) | |
| KY | sale lists | Jefferson commissioner sales (loaded); Fayette upcoming (past list now behind a bot check) | |
| LA | sale lists | Orleans, Ascension (loaded) | LCRAA subscriptions |
| MA | blocked | Rule 4 bars bulk | |
| MD | blocked | DataDome + CAPTCHA | DCA-107 civil judgments feed: $2,775 + $500/month |
| ME | blocked | account required | |
| MI | blocked | hCaptcha; API needs key + OAuth | |
| MN | sale lists | Dakota, St. Louis, Stearns (loaded); MCRO bans bots | judgments extract ~$750 + $150/month |
| MO | blocked | Case.net robots + COR 2.02 | |
| MS | blocked | MEC paid, bots barred | |
| MT | blocked | search-only, no amounts | |
| NC | blocked | WAF CAPTCHA; noncommercial terms | no civil judgment extract |
| ND | blocked | bot check | weekly civil CSV $4,200/year |
| NE | blocked | $17/search; CAPTCHA | |
| NH | blocked | 403 / account | |
| NJ | sale lists | 17 county CivilView sales (loaded); Judiciary bot ban | judgment docket reports |
| NM | blocked | Supreme Court orders bar bulk | |
| NV | weak | Clark sheriff sale pages (no names) | |
| NY | recorded liens only | Cloudflare 403; NYSCEF bans bots | |
| OH | sale lists | Allen, Lorain, Medina (loaded); court sites blocked | |
| OK | sale lists | county sheriff sales (loaded); OSCN robots Disallow / and 2009 OK 78 | |
| OR | sale lists | Deschutes, Josephine (loaded); OSSA feed (owner question: "All Rights Reserved") | OJCIN judgment index $29/month add-on; bulk $1,200 + $575/month |
| PA | sale lists + portal | county sheriff sales (loaded); UJS portal MDJ docket sheets by date filed (owner decision: portal harvest vs AOPC bulk policy) | AOPC bulk ~$80/hour |
| RI | blocked | DataDome CAPTCHA | |
| SC | blocked | robots Disallow /; Rule 610 | |
| SD | blocked | login | money-judgment DB $2,500/year; XML history $3,000 |
| TN | weak | Knox daily hearing dockets (no judgments) | Davidson/Knox subscriptions; Shelby bulk (price unknown) |
| UT | blocked | robots disallows calendars | XChange $40/month |
| VA | blocked | CAPTCHA; OCIS terms; 16.1-69.54:1(C) strips names from bulk | |
| VT | blocked | reCAPTCHA | |
| WA | sale lists | Snohomish (loaded), Thurston sheriff page | AOC bulk hourly; bans commercial solicitation |
| WI | weak | Waukesha, Wood sheriff lists (owner question on "noncommercial") | WCCA REST $12,500/year |
| WV | blocked | CAPTCHA | WVPASS registration |
| WY | blocked | automated access denied | |

## Cheapest paid statewide judgment data (owner decision)
SD $2,500/year; ND $4,200/year; OR $29/month add-on to an OJCIN subscription; MN ~$750 + $150/month;
MD $2,775 + $500/month; WI $12,500/year.

## Process note
The West researcher made 4 catalog queries to data.ca.gov before noticing its robots.txt disallows the
API; nothing was loaded (recorded in west.md).
