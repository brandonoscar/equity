# Free data and stronger matches

Checked 1 and 2 January 2027. Research only: nothing was loaded, bought, requested or changed.

## The short answer

- **The biggest gain I found is already in our storage.** The matcher looks at one name and one address. It ignores the second name on a debt. In 60 debt lists, 15,190 debts name two people who own a parcel together. 59 of those lists print no address, so the matcher can't reach these people by name today.
- **Your boat idea works, as a lead.** When the second person turns up in another record at the owner's address, the match was right about 8 times in 10 in the one county I could check. Good enough to review, not to accept.
- **$50 a month for every county: no.** The cheapest full pull I found is about $4,600 to $4,900, and it skips most commercial property. Nobody posts a national price for judgments or liens.
- **There is more free data.** The best of it: voter files, owner names for 50 more counties, and Louisiana's company filings, which our earlier survey had down as paid.

## What our match tests are missing

Measured on stored records, Pennsylvania left out because another session is measuring it. "Wrong by chance" comes from swapping in a made-up partner and counting how often it still hits.

| Link we could make | What it found | Wrong by chance | Use it as |
|---|---|---|---|
| **Two people on one debt own one parcel together** | 15,190 debts, 8,267 couples, 12 states | 11 of 73,874 made-up pairs | Review first, then likely |
| **Two people on one debt are also together on a deed or mortgage** | 4,553 debts in 9 counties. In 3,715, one of them is on today's owner list | 16 of 19,812 made-up pairs | Review. Helps most in Florida, whose owner list prints one name |
| **A company and a person on one debt, and the state lists that person at the company's address, where they own** | 158 debts, Erie NY only | 0 | Review |
| **Your boat idea: the second person is seen at the owner's address in another record** | 154 judgments in Westchester, 125 right (81%) | about 12% | Review only |
| **How rare the name is, plus the middle initial** | One owner with that name and both initials agree: right street or ZIP 81% of the time. Four or more: 33% | 1.7% | Sorting the review list only |

What to know about these:

- Most of the 15,190 are tax liens, court executions and contractor liens on couples. In the two Georgia lists and Erie NY, 64% to 77% are already released. Few are large commercial judgments.
- 4.6% of the couples show two mailing addresses, so they could be two couples with the same names.
- Part of this exists. `equity.federal_keys` has a two-name rule for bankruptcies in 10 counties and for Westchester judgments. The weekly matcher doesn't use it.
- A person listed behind a company does not owe the company's debt. That link only shows who to look at.
- 1,120 of our 3,916 stored sources are read by no match run: unclaimed property, rental registrations, permits, short-term rentals and others. I did not measure what they would add.

## Free data worth adding, ranked

Ranked by how many matches each should strengthen for the work it takes. The order is my judgment. Only the voter file and the Texas farm list were tested against our records. I or a helper opened every source here unless it says otherwise. All are free.

| # | Source | What it holds | Where | How it helps a match | Work and limits |
|---|---|---|---|---|---|
| 1 | **Florida voter file** ([state page](https://dos.fl.gov/elections/data-statistics/voter-registration-statistics/voter-extract-request/)) | Registered voters with home and mailing address | All 67 counties | Second adult at an address, and how many people share a name | Adapter built. **You have to mail or e-mail the request.** One free request covers a year. Read about: the state page blocks us |
| 2 | **Owner names for 50 counties** ([list](https://github.com/brandonoscar/equity/blob/claude/gifted-franklin-tjets1/research_notes/Free%20data%20and%20stronger%20matches/owner_name_gaps.md)) | 1,739,910 owner names, many with a mailing address | Tulsa OK, Jefferson KY, Davis UT, McLean IL, Comanche OK and 45 more | No owner names means no match at all. At least 9 of the 50 already have debts or deeds stored here | Settings only. Tulsa is one edit to a layer we already read. Most state no terms, so read each county's first |
| 3 | **Voter files open today:** [North Carolina](https://s3.amazonaws.com/dl.ncsbe.gov/data/ncvoter_Statewide.zip), [Franklin OH](https://electionlink.franklincountyohio.gov/portals/ElectionVault/PublicRecords.aspx), [Adams CO](https://adamscountyco.gov/our-county/elected-officials/clerk-recorder/adams-county-elections/records-and-data/voter-lists/), [Boulder CO](https://bouldercounty.gov/elections/maps-and-data/data-access/) | NC file is 514 MB, weekly. Adams has 365,067 voters | One state, three counties | Tested in Surry NC: 29% of voters live at an owner's address and aren't on the deed | NC and Boulder adapters built, the others small. We hold few NC debts with names |
| 4 | **Louisiana company filings** ([index](https://coraweb.sos.la.gov/Documents/Newsletters.aspx)) | Agents, members, managers and officers, each with a street address | Statewide, 2015 to now, about 760,000 companies (estimate) | Person behind a company debtor, and their address | Small adapter, about 620 weekly files. No terms on the page |
| 5 | **IRS small nonprofits** ([zip](https://apps.irs.gov/pub/epostcard/data-download-epostcard.zip)) | About 1.59M nonprofits with an officer's name and street | National | A person's second address | Small adapter, 94 MB |
| 6 | **FAA aircraft and pilots** ([aircraft](https://registry.faa.gov/database/ReleasableAircraft.zip), [pilots](https://www.faa.gov/licenses_certificates/airmen_certification/releasable_airmen_download)) | About 320,000 aircraft with co-owners, 944,000 pilots and mechanics | National | Closest free thing to your boat example: two owners and an address | Aircraft adapter built. It was blocked before and opens now |
| 7 | **USDA farm payments** ([files](https://www.fsa.usda.gov/tools/informational/freedom-information-act-foia/electronic-reading-room/frequently-requested/payment-files)) | Payee, address, farm county and amount. About 4M rows for 2025 | National | Points to farm land and the county it is in | Small adapter, Excel files |
| 8 | **Well records:** [Michigan](https://gisagocss.state.mi.us/arcgis/rest/services/OpenData/public_health/MapServer), [Texas](https://www.twdb.texas.gov/groundwater/data/SDRDownload.zip), [Delaware](https://data.delaware.gov/d/2655-qn8j), [Nevada](https://arcgis.water.nv.gov/arcgis/rest/services/NDWR/Well_Driller_Reports/FeatureServer/0) | Michigan 1,130,871 and Texas 687,061 with owner and address. Delaware and Nevada add parcel numbers | Four states | Old addresses, and a name tied to a property | Settings or a small adapter. Shows the owner when the well was drilled |
| 9 | **Texas farm exemptions** ([data](https://data.texas.gov/d/4uks-rvt8)) | 425,462 names with mailing address | Statewide | Tested: tied 51 debts in 4 counties, none with a swapped name | Settings only. Public domain |
| 10 | **Pennsylvania sales tax licences** ([data](https://data.pa.gov/d/ugeq-ckxd)) | 339,399 legal and trade names with street | Statewide | Sole owner's name to a shop address | Settings only. Public domain |
| 11 | **Trade names with owners:** [Clark NV](https://www.clarkcountynv.gov/government/elected_officials/county_clerk/ffn-data-file), [Sacramento CA](https://services1.arcgis.com/5NARefyPVtAeuJPU/arcgis/rest/services/Fictitious_Business_Names/FeatureServer/0) | 181,819 and 59,403 names. Sacramento lists about 1,700 married couples | Two counties | Person to business | Settings or a small adapter |
| 12 | **Permit files with owner names:** [Raleigh NC](https://services.arcgis.com/v400IkDOw1ad7Yad/arcgis/rest/services/Permits_Other_Than_Buildings/FeatureServer/0), [Alachua FL](https://services1.arcgis.com/MiBZ4u97DWldovjI/arcgis/rest/services/BuildingPermitsCS/FeatureServer/0), [Baltimore County MD](https://bcgisdata.baltimorecountymd.gov/arcgis/rest/services/DevelopmentManagement/ActiveDevelopment/MapServer/0), others | 740,067, 219,021 and 165,089 rows | Cities and counties | Who owned an address on a given date | Settings only |
| 13 | **Food and liquor licences:** [New York food](https://health.data.ny.gov/d/2hcc-shji), [Michigan](https://www.michigan.gov/lara/bureau-list/lcc/licensing-list), [Connecticut](https://data.ct.gov/d/gwv2-eswx), [DC](https://maps2.dcgis.dc.gov/dcgis/rest/services/FEEDS/DCRA/FeatureServer/0) | About 85,000 places (estimate), 36,055, 312,852 and 283,494 rows | Four places | The person behind a restaurant or bar debt | Settings or a small adapter. New York's terms not read |
| 14 | **Texas marriages and divorces** ([files](https://www.dshs.texas.gov/vital-statistics/marriage-divorce-records/marriage-divorce-indexes)) | 179,529 marriages and 79,740 divorces in 2024, back to the 1960s | Statewide | Confirms a couple and catches name changes | Small adapter. County but no address |
| 15 | **FCC licences** ([files](https://data.fcc.gov/download/pub/uls/complete/)) | 1.7M amateur radio, 647,000 family radio, and 404,036 ship licences with the boat's name | National | The nearest thing to a boat list | Needs your ruling: the site refuses our normal loader |

**Open source projects:** none has ready-made data we can use. The useful one is [OpenAddresses](https://github.com/openaddresses/openaddresses), a list of 1,165 parcel map links that led to part of item 2. The Accountability Project has 2.8 billion records and bars commercial use.

**Boats:** no state I could check posts its boat owners as a free file. Texas gives one free after a form where you certify the use is lawful. Virginia sells about 250,000 boats for $3,095. Washington, Minnesota and North Carolina are closed to us, and 29 states are still unknown.

## Cheap national data: no

| Seller | What it really costs | Catch |
|---|---|---|
| [RentCast](https://www.rentcast.io/api) | About $4,600 to $4,900 per national pull. About $1,633 for our ten thin buying states | No office, retail, industrial or farm property |
| Realie | $19,670 | Data must be deleted when you stop paying |
| Landstats | $85,185 for every state. $11,820 for AL, GA, LA, MI, PA and SC together | One-time price, and you keep it |

These are the sellers' posted prices and my arithmetic. I did not test any seller's data. RentCast has a free plan with 50 requests a month that could show how full its records are.

## How to find the most people in every county

In this order, because each step depends on the one before:

1. **Owner names.** 1,092 counties have no owner names here: 41.7 million parcels, about 26% of the country. Item 2 fixes 50 of them.
2. **The second name.** Use the links in the first table on debts we already hold.
3. **Voter files,** where the law allows. Nothing else free covers most adults. Nine states and DC set no limit on use: AK, AR, CO, FL, MI, MS, NC, OH and WI.
4. **Company filings,** for every debt against a business.
5. **National lists** (items 5, 6, 7) to fill in second addresses.
6. **Local lists** (permits, licences, wells), one place at a time.

Two gaps free data won't close soon. **California** (55 of 58 counties) and **New Jersey** (20 of 21) hold owner names back on purpose. For company officers, AL, GA, IN, MI, NC, NJ, SC and WV have no free file. Florida's is free but needs the state's published login, which you put on hold on December 15.

## What needs your yes

| # | Decision | My pick |
|---|---|---|
| 1 | Build the two-name check into the weekly matcher, for review only, as a pull request | Yes, first |
| 2 | Load items 2 and 4 to 12, a few at a time. Merging one starts its load | Yes, Tulsa and Louisiana first |
| 3 | Voter files: use them only to confirm who someone is, never to contact them. Remove birth dates from the built adapter before any load (it keeps them today) | Yes |
| 4 | Send the Florida voter request, and the Texas boat form | Yes to Florida. Texas needs your signature on the use |
| 5 | Counties whose official copy leaves names out while another public map shows them: Washington, Clackamas and Marion OR, San Mateo, Santa Cruz and San Benito CA, Montgomery VA | Ask the counties first |
| 6 | 30 counties (582,661 names, 21 in Iowa) on the Schneider company's map server, which posts no terms | Hold until its terms are found |
| 7 | 77 more counties (5.9 million names, such as San Diego CA, Allegheny PA and Warren OH) on maps whose owner is a third party or unknown | Don't load. Ask each county for its own list, Warren and Allegheny first because we hold debts there |
| 8 | FCC files through a different download tool than our loader | Your call |
| 9 | Marriage codes, left out today in 148 recorder settings | Later. Nobody has measured the gain |
| 10 | A lawyer on Washington state's limit on commercial lists, and New Jersey's Daniel's Law | Before loading those counties |
| 11 | Charlotte NC's lien list, which we already store: its [catalogue entry](https://www.arcgis.com/home/item.html?id=107e93008cbc4430ad2a3afafa839a24) now shows a non-commercial licence (CC BY-NC-SA) | Pause it and ask the city |

## What I did and didn't check

- I opened the top picks myself: counts for 15 county layers, Tulsa, Louisiana, the IRS, FAA and Texas files, the Sacramento and Pennsylvania lists, and the RentCast terms.
- Two picks my helpers ranked first were wrong, and I took them out. South Dakota's 27-county map server bars scripts and business use. Leelanau MI and Fremont CO also bar outside use.
- The map search is not finished: 34% of the national catalogue and 49% of the services in counties with no owner names were opened. There is more to find.
- The voter test is one rural county and counts residents, not debtors. The company test is one county.
- Mistakes: some sites were read before their robots.txt was checked, and some of those bar Claude. Their data is left out. Part of one scan ran faster than one request a second. Details are in the notes.

Full notes, with every link and count, are in `research_notes/Free data and stronger matches/`.
