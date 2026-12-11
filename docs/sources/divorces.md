# Divorce and dissolution case data: what is free

Survey of 2026-12-11 (audit item H2, "Marriage/divorce and probate sources"). Nothing is
built. Rules applied, as for every source: free, no login, account, CAPTCHA or signed
agreement; robots.txt as the project's client reads it; no bot-wall workarounds. Divorce
files name private people and often hold children's names, support amounts and abuse
allegations, so terms of use and state confidentiality rules were checked as well.

## Why it could matter

A divorce decree divides real property (a quitclaim deed from one spouse to the other) and
can award a money judgment or an equalization lien. For recovery work the useful facts are:
the case number, the filing and decree dates, and the two parties. That would explain a
transfer between spouses after a debt (`src/equity/matching/transfers.py`) and a surname change
(`person_name_change_address` in `src/equity/matching/resolve.py`). The project already reads
the deed side of this from recorder indexes. It does not read the court side.

## Current policy in the repo

Domestic relations data is excluded on purpose (data minimization):

- `config/courts_state/fl.hernando.civil.yaml` drops DR (domestic relations) rows at fetch time
  and never stores them.
- `config/recorders/ut.utah.recorder_index.yaml` excludes divorce decrees, with marriage, birth
  and death certificates.

Any source below would need the owner to reverse that decision first. Where a source is
added, keep only the case number, the dates, the case subtype and the two parties. Drop
domestic violence, paternity, support (IV-D, UIFSA) and name-change rows, children and
every free-text field.

## Free now (no login)

| Source | What it has | Status |
|---|---|---|
| Hernando County FL Clerk, daily Civil Data Index (`subscriber.hernandoclerk.com/data_files/civil_data/YYYY-MM-DD.csv`; terms page hernandoclerk.com/clerk-data-subscriptions/, "Files no longer require an account") | One pipe-delimited row per party of every civil case filed that day, DR included: case type `DR` / `DOM REL`, filing type (`DISSOLUTION`, `SIMPLIFIED DISSOLUTION`, plus domestic violence, paternity, support and name-change petitions), filing date, status, party type (Petitioner / Respondent), name and street address. 6 sampled days (2026-12-01 to 12-09) held 14 dissolution cases (28 party rows, all with an address). New filings only: no decree, no judgment, no property award. | Already fetched by `fl.hernando.civil`. DR rows are dropped there by policy. Re-enabling dissolution rows only is a one-line config change (`case_type_codes`) plus a filing-type filter, after an owner decision. Robots: the file host answers 404 for robots.txt (no rules); hernandoclerk.com asks Crawl-delay 10. |
| Iowa Polk County Sheriff writs (`ia.polk.sheriff_writs`, already built) | Sheriff writs of execution by court case; the case-type map includes `DR` (domestic relations), so writs enforcing a divorce money judgment can appear. | Already loaded; no DR filter. Worth a check by the owner on whether DR writs should stay. |
| Historical indexes: Connecticut Divorce Index 1655-1953 and "Divorces in Superior Court Record Books 1716-1798" (CT State Library, Socrata `nec2-j5qx` and `3txk-7972` on internal-data.ct.gov); Nova Scotia divorce court files 1759-1960 (data.novascotia.ca `8sd2-rnup`) | Genealogy indexes | Too old for recovery work. Not useful. |
| Illinois IDPH divorces by county 2000-2009, state totals 1958-2009 (illinois-edp.data.socrata.com `hzm8-4td4`, `kgqx-pp6h`) | Counts only | No cases. Not useful. |

No state or county open-data portal publishes current divorce cases. The Socrata discovery
API was searched for "divorce", "dissolution", "domestic relations" and "marriage" on
2026-12-11 and found only the historical and aggregate sets above.

## Phase 2 (login, records request, robots-blocked or per-case search)

Under the owner's sourcing phases (phase 1 is free and simple; phase 2 is logins, records
requests and scraping; phase 3 is paid), none of these is used until the owner moves to
that phase.

| Source | URL | What it would take |
|---|---|---|
| Alaska Court System, public scheduled reports and CourtView | public.courts.alaska.gov/web/scheduled/docs/ ; records.courts.alaska.gov | The reports page answered 403 from here on 2026-12-11 (its terms page earlier showed a JavaScript challenge), and records.courts.alaska.gov/robots.txt is `Disallow: /`. Admin. Rule 37.8 provides bulk court data by written request and agreement: route is a records request. |
| Washington Courts, statewide name search | dw.courts.wa.gov | robots.txt `Disallow: /`. Bulk is by JIS data dissemination agreement (request, fee). |
| Connecticut Judicial Branch, family case look-up | civilinquiry.jud.ct.gov | robots.txt `Disallow: /` (except the legal-notice list). Bulk data by request to the Judicial Branch. |
| Maryland Judiciary Case Search | casesearch.courts.state.md.us | Per-case search behind a click-through disclaimer; robots.txt answered 403 here. Bulk MDEC and case-search extracts are sold by the Judiciary (request plus fee: phase 3). |
| Oklahoma State Courts Network (family and domestic, `FD` cases) | www.oscn.net | Free per-case docket search; robots.txt gave no rules on 2026-12-11 (its terms not yet read), but there is no bulk file. Would be a per-case scraper with a strict rate: phase 2. |
| Ohio county domestic relations courts (e.g. Franklin and Cuyahoga DR dockets) | each county clerk's or court's site | Per-case web search, often behind CAPTCHA or terms that bar automated access; bulk by public records request (Ohio R.C. 149.43) to each clerk. |
| Iowa Courts Online | www.iowacourts.state.ia.us | Free name search (the host answers with a redirect; not followed here); bulk by request to the State Court Administrator. |
| Florida clerks, other counties | each clerk's site | Most sell daily case extracts by subscription or behind an account (phase 3); Miami-Dade's clerk answers a Cloudflare challenge (`recorder-sources.md`). Fla. R. Gen. Prac. & Jud. Admin. 2.420 keeps much of a family file confidential. Only Hernando's index was found free. |
| State vital records divorce indexes (e.g. Texas DSHS, which issues divorce verification letters) | dshs.texas.gov/vital-statistics | Verification letters and index extracts by request and fee, one name at a time; not bulk. |
| California | county superior courts | CDPH holds no divorce records after 1984. Case look-up is per county, mostly per-case and many behind CAPTCHA. Bulk by request to each court. |

## Not available

- New York: matrimonial files are sealed for 100 years (Domestic Relations Law section 235);
  only the parties and their lawyers may see them. No index is public.
- Commercial aggregators (court-record resellers): paid, and they resell personal data under
  FCRA-type terms. Out of scope.

## If the owner wants one source

Hernando's dissolution rows are the only free, current, bulk source found. They are new
filings with both spouses' addresses, but no decree or property division. The cheapest test
is to keep `DISSOLUTION` and `SIMPLIFIED DISSOLUTION` rows in `fl.hernando.civil` as a
separate case type, with the parties only, and see how often one spouse's quitclaim follows in
the Hernando Official Records index. That needs the owner's sign-off on reversing the
data-minimization rule first.
