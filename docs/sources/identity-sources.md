# Identifying sources: have, don't have, new, turned down

Sources that say who a person or company is: names tied to an address, a company, a licence or
an asset. Checked 2026-12-25. Row counts are businesses or licences stored in the lake that day
unless a line says otherwise. Rules: no login, key, payment or CAPTCHA; robots.txt and terms as
published; commercial use allowed; no Social Security numbers or birth dates stored.

## The top 5 (built and loaded 2026-12-25)

Ranked by how many people or companies each one ties to an address or to each other, how much of
that is not already stored, and how directly it says "owner" or "officer".

| # | source_id | What it adds | Size | Limits |
|---|---|---|---|---|
| 1 | `us.dol.form5500` | Every U.S. employer that files for a benefit plan: EIN, name, trade name, mailing and location address, earlier names, who signed | 958,436 employers (2024 and 2025 filings) | A signer is an employee or officer, not proven an owner |
| 2 | `us.epa.frs.owners_operators` | Owner, operator and parent company of regulated sites (gas stations, dry cleaners, plants, building sites), at the site's street address | 1,977,582 sites, 3,060,036 owner, operator and permit-holder names | Some records are decades old |
| 3 | `ca.san_diego.businesses` | Owner behind every San Diego business, active and closed; most are sole proprietors | 635,176 | One city |
| 4 | `tx.rrc.p5_organizations` | Officers, partners, owners and agents of Texas oil, gas and pipeline operators, each with an address | 78,489 organizations, 185,708 officer records | One industry; most organizations are inactive |
| 5 | `us.irs.ptin_holders` | Every paid tax preparer: name, trade name, business address, profession | 784,540 | Says where someone works, so it is searched but not used to link people to property |

The five hold 4,434,223 businesses and sites. State match runs and the search index pick them up at
their next run after this code is merged; no match run has read them yet.

Two rules protect the matcher, which links a person found at a company officer's address to that
company automatically:

- One name signs benefit forms for about 50,000 employers. Names on filings of more than five
  employers are left out (4,783 names in the 2024 and 2025 files).
- People who only sign a benefit form, file a P-5 for an operator, or hold a site's permit are
  stored without an address, so none of them can be taken for the owner of its property.

## Have

| Kind | Sources |
|---|---|
| State company registries | CO 3.15M, CT 1.31M, DC 300k (with beneficial owners), IA 352k, NY 4.29M (plus 7.26M filings and 7.49M name changes), OR 571k, PA 2.39M, RI (weekly new entities, 8k) |
| State tax rolls that name businesses | TX franchise taxpayers 3.56M, TX sales tax permits 898k, FL tangible property roll 511k |
| Secured loan filings (UCC) | CO, OR. CT is broken: 834 filings stored of 853,668 rows the state publishes (checked 2026-12-27) |
| Licence boards | IL 3.9M, TX 976k, FL 705k, CA real estate 423k, CA contractors 246k (606k officer records), and CO, CT, DE, VA, WA and others |
| City business licences | Los Angeles, San Francisco, Chicago, Philadelphia, New Orleans, Baton Rouge and others |
| National | Truck carriers 4.54M, health providers 1.99M, tax-exempt organizations 1.99M, PPP loans 11.5M, SBA loans 2.2M, federal award recipients 29.2M (load unfinished), SEC Form D, insiders and advisers, banks, credit unions, mines, lobbyists |
| People | FL hunting and fishing licences 2.94M; unclaimed property lists (Orange County CA 7M, OK 2M, OH, NJ, MO); NYC landlord registrations and building permits |

## Don't have: built, but the data is missing

| Source | Why |
|---|---|
| Nonprofit officers (`us.irs.990_officers`) | 1 of 59 parts loaded; the IRS site answers today, so it only needs a run |
| Aircraft owners (FAA) | The FAA site answers our client 403 |
| Radio and tower licences (FCC) | 403 |
| Gun dealers (ATF), wage and safety cases (DOL), trademarks and patents (USPTO) | The site blocks scripts or needs a key |
| NC voter file | An adapter exists and older notes call it loaded; no voter source is in the lake |

## New: found today, not built

| Source | What it adds | Size |
|---|---|---|
| Colorado trade names (data.colorado.gov `u7sb-g482`) | Person or company behind a trade name | 290,925 |
| NYC DOB NOW job filings (`w9ak-ipjd`) | Person who signs for the owner company, by lot; overlaps the permits already stored | 1,000,318 |
| GLEIF legal entity identifiers | Parent company links; mostly large companies | 3.5M worldwide, about 366k U.S. |
| Texas TCEQ owners and operators (`cbhe-8f45`, `jx8f-z4hu`) | Owners of tanks and regulated sites | 147,576 |
| Delaware trade names (`i7m4-42sn`) | Person or company behind a trade name | 7,670 |

## Turned down, and why

| Source | Reason |
|---|---|
| Vehicle and driver records | Federal law (DPPA) limits their use |
| Campaign donors (FEC) | Federal law bans commercial use of the names |
| Boats (Coast Guard) | Owner names were removed from the public file, and the site blocks scripts |
| Farm payments (USDA FSA) | The site drops our declared client |
| Federal contractor registry (SAM.gov) | Login |
| FL company officers (Sunbiz) | Published login; the owner said "Not now" on 2026-12-15 |
| TX company officers (Comptroller) | Account needed |
| OH, NV, AK company registries; CA unclaimed property | Bot wall or CAPTCHA |
| VA company registry; GA registry portal | robots.txt disallows it |
| VT company registry | Login |
| GA ($1,000 plus monthly), IN ($8,000 to $9,500), NC ($2,750 first year), SC ($12,000 a year), WY ($10,200 a year), KY ($2,000 a month), TX SOS ($1,350) | Paid; prices from docs/sources/business-registry-sources.md, several not confirmed with the state |
| Nonprofit data from ProPublica | Terms do not allow resale; the IRS files hold the same facts |
| Voter files outside NC | Request, fee, or a ban on commercial use, by state (docs/voter_file_requests.md) |

## Publisher pages for the five

- Form 5500: dol.gov, EBSA "Form 5500 Datasets"; files on www.askebsa.dol.gov, monthly
- EPA: epa.gov/frs/epa-state-combined-csv-download-files, about monthly
- San Diego: data.sandiego.gov/datasets/business-tax-certificates (public domain licence), daily
- Texas RRC: rrc.texas.gov "Data sets available for download", P5 Organization, monthly
- PTIN: irs.gov "PTIN information and the Freedom of Information Act", about twice a year
