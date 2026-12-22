# Filling the data gaps for free

Written 2026-12-22. Shares are from the coverage count made the same day (branch
`claude/epic-babbage-ajcv0w`, `reports/US data coverage by item.md`). Counts marked *measured*
were read from the lake while this was written; loads are still running, so they rise.

## Bottom line

- **The largest free gain was already written but never run.** 150 county recorder sources had
  nothing in the lake. 130 of them, plus 17 that had stalled partway, are loading now.
- **Finishing every recorder county we have a loader for takes full mortgage history from about
  3% of US parcels to about 8%.** Free websites alone do not reach 50%: the big counties sit on
  vendor sites that block or forbid automated reading.
- **The route past that is records requests.** They are legal and free or close to it, and
  Florida, New York, Texas and Georgia come first. They need a person at the business to send them.

## The rules used

A source counts as free and legal here only if it needs no payment, password or account, shows no
CAPTCHA or bot check, is not disallowed by robots.txt, and has no terms banning automated
reading. Clicking through a disclaimer and free guest sessions are allowed (owner rulings in
`docs/sources/access-rulings.md`). None of this is legal advice.

## The four that matter most

| Gap | We have | Free, legal way to fill it | Status |
|---|---:|---|---|
| **State court judgments** | about 2% | 1. Recorded judgment liens in county recorder indexes. 2. Court dockets open by date: 4 PA counties, Hamilton IN, Utah weekly lists, WA statewide search. 3. Records requests for clerks' judgment indexes. | 1 and the PA dockets loading here; Utah and WA in other sessions; 3 drafted, not sent |
| **Mortgages** | 3.8% (4.6% since 2016) | Recorder indexes (names, dates, book and page). HMDA adds amount, rate and term, but no borrower name or address, so it supports a recorded mortgage and never replaces one. | Both loading |
| **Deeds** | about 20-37% | Recorder indexes; assessor sales files where a state publishes them. | Loading |
| **Releases** | about 5% | The same recorder indexes. A release matters as much as the mortgage: without it a paid loan looks open. | Loading |

### What has landed so far (measured)

| State | Counties with data | Documents | Deeds | Mortgages | Releases | Judgments | Tax liens |
|---|---:|---:|---:|---:|---:|---:|---:|
| WV | 32 | 220,329 | 40,222 | 20,610 | 45,767 | 16,747 | 13,110 |
| TN (Shelby) | 1 | 14,378 | 3,407 | 2,806 | 3,843 | 693 | 243 |
| OH | 3 | 13,454 | 3,733 | 2,656 | 2,478 | 9 | 6 |
| OR | 11 | 9,562 | 2,253 | 1,918 | 1,223 | 19 | 37 |
| NC | 6 | 3,686 | 1,102 | 610 | 753 | 2 | 0 |
| NE | 1 of 61 (one shared site, read in turn) | 3,657 | 880 | 917 | 988 | 3 | 41 |
| MS, TX, MT, ID, NV | 7 | 4,726 | 987 | 765 | 912 | 35 | 21 |
| **Total** | **61** | **269,792** | | | | **17,508** | |

"Judgments" counts documents recorded as a judgment, court order or abstract of judgment. Some are
orders that carry no money amount; 4,592 of West Virginia's 16,747 state one. West Virginia had no
state or local judgment source before.

### The 17 stalled loads picked up again

PA civil judgments in Butler (74% done), Dauphin (12%), Lancaster (88%) and York (21%); recorder
indexes in Merrimack NH, Churchill and Elko NV, Chelan, Douglas and Pend Oreille WA, Highlands,
Brevard and Osceola FL, Grand and Eagle CO, Pickens SC and Dauphin PA.

## Every other gap

| Gap | We have | Free, legal way to fill it | Status |
|---|---:|---|---|
| Parcels | 75% | County GIS layers. CA, MI, PA, GA, KY, VA, MO and LA are 57% of what is missing. | Other sessions |
| Owner names | 64% | NJ and CA withhold names from the bulk file. Deed grantees in recorder indexes give the owner instead. | Comes with recorder loads |
| Values | 56% | Assessment rolls, county by county. OH (13%) and NJ (0%) have parcels but no values. | Not started here |
| Foreclosure notices | about 5% | Lis pendens and default notices in recorder indexes; sheriff-sale lists. | Loading |
| Bankruptcies | 92% | Nothing needed beyond the current feeds. | Done |
| Federal judgments | about 100% | Added: judgments registered from one federal court in another (1,567 cases). | Done |
| Federal tax liens | 5% | Recorder indexes. For businesses, state filing offices: CO, CT and OR publish free bulk files. | Loading |
| State tax liens | unknown | Recorder indexes; the Connecticut 90-day list and Mississippi's lien registry by request. | Loading; requests not sent |
| Tax-delinquent | 15% at most | County treasurer lists; many are published only before the yearly sale. | Existing feeds |
| Evictions | about 3% | Added: monthly counts by county (120,357 rows, no names). Case records only where a court publishes them. | Counts done |
| Business registrations | 13% | Free state files: CO, CT, DC, IA, NY, OR, PA, TX, RI are in. Most other states charge or need an account. | Free ones done |
| HOA liens | about 0% | Mostly a labelling gap. In ten weeks of Osceola FL, 87 were typed as HOA liens and 192 more sat under "statutory lien" with an association as creditor. Type them by creditor name. | Proposed, not built |
| Mechanics liens | unknown | Recorder indexes. | Loading |
| Zoning | under 1% | State maps first (6 in), then city layers. | Not started here |
| HMDA | 0% | Free federal files. | 205 counties loading (250,367 loans in); all US is about 15 GB |
| Flood zones, buildings | 0% | FEMA and Overture, both free; loaders written. | Waiting on storage: about 51 GB and 57 GB |
| Census tracts, incomes, fair rents, opportunity zones, orphan wells | 0% | Free federal files. | Loaded today |

## What free websites will not give us

| Blocked | Where | Why | What is left |
|---|---|---|---|
| GovOS PublicSearch and CountyFusion | about 100 offices in TX, OH, MI, PA, SC, NM, CO; many more on CountyFusion | Bot wall; robots.txt disallows all | Records request |
| Fidlar | "150+" counties in IA, IL, MI, OH, IN, MO, KS | Bot defense, reCAPTCHA | Records request |
| GSCCCA | all of Georgia | Paid; terms ban robots | O.C.G.A. 50-18-71 request, clerk by clerk |
| MDLandRec, Iowa Land Records, eClerks LA | MD, IA, LA | Login | Records request; an owner ruling on accounts |
| Statewide court searches | AZ, CT, DC, HI, KS, KY, MD, MA, MI, MN, MO, NC, NH, NJ, NM, OK, RI, SC, VT, VA, WI | CAPTCHA, bot wall, or terms or robots.txt that forbid it | Recorded judgment liens; records request |
| Indiana statewide judgment books | 111 court groups | Terms ban automated reading | Ask the court for permission |

Details and links: `reports/Nationwide recorder and judgment sweep.md`.

## Records requests, in order

Nothing has been sent. Eight drafts are ready in `docs/records_request_kit.md`. The two best for
judgments and mortgages:

1. **Florida clerks (Pinellas, Orange, Duval)**: the official-records index export. Chapter 119
   limits the charge to the cost of the copy, plus staff time when a request is extensive.
2. **Georgia superior court clerks (Fulton, Cobb, DeKalb, Gwinnett)**: the statute requires a
   flat-file export from the clerk's existing program.

Then West Virginia (no search fees), New York and Texas. The statutes need a lawyer's check first
(`reports/Recorder data records laws by state.md`).

## One large county that turns on one page

**Maricopa County AZ (Phoenix, about 1.7M parcels).** The recorder runs an open JSON service: 424
deeds of trust came back for 2026-12-01, with names, codes and dates but no amounts. Its main site
shows a bot check, so its terms could not be read, and nothing was built. Someone has to open
`recorder.maricopa.gov` in a browser and read the terms.

## Problems found and fixed on the way

- **Document types were missing.** Klamath OR had typed 0 of 811 documents, because its pages
  print "M-TD" where the config says "TD". It now types about 80%. About 780 plainly named types
  were mapped across 121 counties, and West Virginia tax liens take their type from the creditor
  named (state tax department or IRS).
- **Some vital and military records had been stored.** About 200 rows (mostly West Virginia
  "out of county death" entries, a few death certificates and discharge papers) passed the
  exclusion list under unexpected names, and the first upload copied some to the private bucket.
  The exclusion now applies to every one of these platforms, the local rows are gone, and
  the stored files in the seven affected counties were replaced and checked against them.
- **Loading is about twice as fast**, and one bad day on a county site no longer stops the rest.

## Still open

- Gilmer and Mason WV: their sites answer 503. Retry later.
- Umatilla OR: "reconveyance or satisfaction (full or partial)" stays untyped on purpose. Calling
  a partial release a full one would overstate equity.
- `us.irs.990_officers`: one IRS file uses a compression our reader does not support.
