# Address points (US DOT National Address Database)

`equity.address_points` answers one question offline and exactly: **is this street address a
real address point, and what are its canonical parts?** It looks the address up in the US DOT
National Address Database (NAD) and returns every NAD point at it, with the NAD's own unique
id (UUID), its spelling of the house number and street, unit, postal city, municipality, ZIP,
county name and county FIPS, coordinates, the provider's parcel id where given, and the
provider. Nothing is fuzzy and nothing is a model: the match is equality on keys made with the
matcher's own address rules.

```
uv run python -m equity.address_points fetch --state OH        # ~1.5 h, polite, resumable
uv run python -m equity.address_points build --state OH --drop-parts
uv run python -m equity.address_points lookup "123 Main Street Apt 4" --zip 43215
uv run python -m equity.address_points status
uv run python -m equity.address_points match-rate --state OH   # counts only
uv run python -m equity.address_points latency --n 1000
```

From Python: `address_points.lookup(line, zip5, city, state)`, or a `Lookup(db)` object for
many calls (`lookup`, `canonical_key`, `compare`). `search --address` (and the MCP `address`
tool) adds an `address_point` field to its output; see below.

## The rule (address_point.exact, version 1)

* An NAD point's line is its full house number and full street name as the NAD gives them
  (`AddNo_Full`, `StNam_Full`; built from the parts when blank). Its key is
  `street_norm(line)`: the matcher's own macro (`matching/review.py`: USPS Publication 28
  words, so STREET = ST, NORTH = N, FIFTH = 5TH = 5, punctuation dropped).
* A queried line loses a trailing unit with the matcher's `unit_strip` (APT 4, # 2B, STE 100,
  UNIT C) and takes the same `street_norm`. The key is (state, ZIP, line key). A building's
  sub-unit points share its key, so every point at the key is returned (with its `unit`).
* `verified`:
  * `yes`: at least one point has the key (with no ZIP: the city equals the point's postal
    city or municipality under `street_norm`);
  * `no`: the state is built and no point has it; when the same line exists in another ZIP
    of the state, those ZIPs are listed in `other_zips` (evidence, never a hit);
  * `unknown_state`: the state is not built, or the state cannot be told (no state given
    and the ZIP has no NAD point in any built state).
* The key equals the matcher's `base_key` form, so `Lookup.canonical_key()` returns
  `<line key>|<zip5>` for the one NAD ZIP an address names (None when it names none, or the
  line exists in several ZIPs and no ZIP was given).

A house number spelled differently from the NAD (`12-A` against `12A`) or a street the NAD
names differently (a route number against a local name) is a miss: the rule does not guess.

## Search and the matcher

`search --address "..." --zip 12345` output (and the MCP `address` tool) now carries:

```
"address_point": {"verified": "yes", "state": "OH", "release": "r24",
                  "query_key": "123 MAIN ST", "rule_id": "address_point.exact",
                  "hit_count": 1, "hits": [{"uuid": "...", "line": "...", "unit": null,
                  "post_city": "...", "municipality": "...", "zip5": "...", "county": "...",
                  "county_fips": "39049", "lon": ..., "lat": ..., "parcel_id": ...,
                  "placement": "...", "nad_source": "State of Ohio", "objectid": ...}]}
```

It is evidence only: the parcels and parties found and every grade are unchanged.

The matcher is **not** changed (`resolve.py`'s grade rules are the owner's decision). It can
call `Lookup.compare({line, zip5, city, state}, {...})`, which reports whether both sides are
NAD points and whether they share one (`same_point`), and `canonical_key()`. Ways this could
feed grading, for the owner to decide:

1. **Same NAD point as A evidence.** Today grade A needs the debtor address to equal the owner
   mailing or situs address under `street_norm` and ZIP. A rule "both resolve to the same NAD
   UUID" is the same test plus proof the address exists; it would also accept the same point
   written with a unit on one side only (the base key already does this for B).
2. **ZIP repair.** A debtor line that is no point in its stated ZIP but a point in exactly one
   other ZIP of the state (`other_zips`) is probably a mistyped ZIP. A rule could compare on
   the NAD ZIP, as a B (review) case.
3. **Not an address.** A debtor "address" that is not an NAD point in a fully covered state
   (court addresses, a creditor's office) could be flagged for review rather than matched.

Each of these is a new rule with its own id and tests, after golden-case review.

## Source, release and terms

* **Publisher:** US Department of Transportation (NAD@dot.gov). Release **24**, "compiled on
  September 30, 2026" (data.transportation.gov dataset pages `yw36-suxr` and `fc2s-wawr`,
  read 2026-12-22; the release number is in the file names `NAD_r24.gdb.zip` and
  `NAD_r24.txt` and in the age-of-data attachment `..._v24_Release`). The ArcGIS item
  description still reads "compiled on June 30, 2026", but its row count is release 24's:
  99,226,272 in the service, the same as the release 24 text file's profile.
* **Distribution today:**
  * File geodatabase: `NAD_r24.gdb.zip`, 10,949,783,397 bytes (data.transportation.gov
    `yw36-suxr`).
  * Text: `TXT.zip`, 8,477,543,836 bytes, holding one file `TXT/NAD_r24.txt` of
    42,111,724,256 bytes (99,226,272 rows, 60 columns, CSV with a BOM) compressed with
    **Deflate64** (zip method 9), plus `NationalAddressDatabaseMetadata.xml`
    (data.transportation.gov `fc2s-wawr`; layout read from the zip's central directory with
    one 64 KB range request).
  * ArcGIS feature service (query only, JSON / GeoJSON / PBF, 2,000 rows per page):
    `services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/Address_Points_from_National_Address_Database_view/FeatureServer/0`,
    and a WFS (`dservices.arcgis.com/.../National_Address_Database_Public_WFS/WFSServer`).
  * There are **no per-state files**.
* **Schema** (release 24, as served): OID, AddNum_Pre, Add_Number, AddNum_Suf, AddNo_Full,
  St_PreMod, St_PreDir, St_PreTyp, St_PreSep, St_Name, St_PosTyp, St_PosDir, St_PosMod,
  StNam_Full, Building, Floor, Unit, Room, Seat, Addtl_Loc, SubAddress, LandmkName, County,
  Inc_Muni, Post_City, Census_Plc, Uninc_Comm, Nbrhd_Comm, NatAmArea, NatAmSub, Urbnztn_PR,
  PlaceOther, PlaceNmTyp, State, Zip_Code, Plus_4, UUID, AddAuth, AddrRefSys, Longitude,
  Latitude, NatGrid, Elevation, Placement, AddrPoint, Related_ID, RelateType, ParcelSrc,
  Parcel_ID, AddrClass, Lifecycle, Effective, Expire, DateUpdate, AnomStatus, LocatnDesc,
  Addr_Type, DeliverTyp, NAD_Source, DataSet_ID. There is no county FIPS column: `build`
  maps the `County` name to its FIPS with the Census 2020 county table
  (`src/equity/data/county_fips_2020.csv`, `geo.norm_county_name`); a name that is no county
  of the state gets none.
* **Terms** (the service's license text and the ISO metadata's constraints, read
  2026-12-22): "The NAD is a work of the federal government and as such is not subject to
  copyright protection in accordance with 17 U.S.C. § 105. It is available for re-use without
  limitation or restriction." data.gov lists the datasets as public domain (CC0). Provided
  "as is", with no warranty, "not ... a legal description"; users agree to hold USDOT
  harmless. The service asks for **acknowledgment** of USDOT, the U.S. Census Bureau
  Geography Division and the partners (for Ohio: State of Ohio).
* **Restriction honored:** "Although the NAD is open data, it is not intended for use as a
  mailing list and is subject to individual state statutes that prohibit its use as a
  mailing list." The module therefore answers lookups for addresses already in hand only: it
  has no export, list or dump command, and search shows points only for the address asked.
* **Provider exceptions:** none found that exclude a provider's rows from re-use; USDOT's
  terms above cover the service. `EXCLUDED_SOURCES` in the module (provider name → reason)
  drops a provider's rows at fetch and counts them in the manifest, should one appear. The
  USDOT disclaimer page (`transportation.gov/gis/national-address-database/...-disclaimer`)
  and the NAD home page answered **HTTP 403** to this session's client, so their full text was
  not read; the terms above come from the service and the metadata, which carry the same
  disclaimer.
* Every fetch records the release, compiled date, file sizes, the service, the OBJECTID
  block, row counts, providers seen, exclusions and the terms in
  `data/address_points/parts/<ST>/manifest.json` (copied into the `meta` table at build).

## How one state is fetched

The national files do not fit the working budget (about 750 MB free above a 2,050 MB floor):
the text zip is 8.5 GB, and it is one Deflate64 stream, so reading one state from it with
range requests would still mean streaming and inflating the whole 8.5 GB (states are not
alphabetical in it) and a Deflate64 decoder (Python's `zipfile` has none). The geodatabase is
larger. So `fetch` reads the feature service:

1. In the service, rows keep the release's physical order, grouped by provider: one state's
   rows form one contiguous OBJECTID block (for Ohio 60,348,082–65,892,182, 5,544,101 ids, no
   gaps). `fetch` probes every 1,000,000 ids, then bisects both edges (~140 one-row queries).
2. It reads the block in pages of 2,000 by OBJECTID range (index-backed, under 1 s each; a
   filter on `State` alone times out at ~55 s), keeps rows whose `State` is the state, drops
   excluded providers, and writes Parquet parts of 100,000 ids (resumable).
3. It checks the count against the service's own statistics per 1,000,000-id window
   (`count` where `State` = the state; ~35 s each).
4. A few rows of a state can sit in a neighbor's block (a county's file reaching over the
   line; e.g. 8 Colorado rows inside the New Mexico block). `--full-scan` finds them with the per-window
   statistics over every id outside the block (~100 queries); `--stray-window LO:HI` reads
   known windows. For release 24, a full per-window census (below) found **no** Ohio rows
   outside its block.

Requests go through the project's polite client (robots.txt, 1 s spacing, retries); the probe
census ran one query at a time with 5 s pauses. A disk guard stops `fetch` and `build` when
free space falls under 2,100 MB.

## Coverage and measurements

Built: **Ohio only** (provider: State of Ohio). New Hampshire has **no** NAD points in
release 24; New Jersey (3,754,070) was the other candidate.

| Ohio, release 24 (measured 2026-12-22) | |
|---|---|
| rows | 5,544,101 (provider State of Ohio; service count in the block 5,544,101; complete) |
| keys | 5,013,472 distinct (state, ZIP, line key); 1,216 ZIPs; 590,833 points carry a unit |
| county FIPS | all 88 Ohio county names mapped; no row without one |
| provider parcel id | none (Ohio's rows carry no `Parcel_ID`) |
| fetch | 5,735 s (1 h 36 min): ~2,770 pages, ~140 probes, 6 statistics queries |
| Parquet parts | 248,436,217 bytes (57 parts, ~45 bytes a row; dropped after the build) |
| build | 10.3 s |
| `nad.duckdb` | 353,644,544 bytes (~64 bytes a row) |
| lookup latency | 13.7 ms mean over 2,000 sampled points (one warm connection; includes telling the state from the ZIP) |

Match rate, Ohio addresses in the search index (`match-rate --state OH --sample 20000 --pool
200000`, seed 7: 200,000 Ohio addresses sampled, then the first 20,000 distinct situs lines and
the first 20,000 distinct owner mailing lines in a fixed hash order; counts only). "Raw" = the
line upper-cased with spaces collapsed equals the NAD's own spelling in the same ZIP; "keyed" =
address_point.exact (unit dropped, `street_norm` on both sides):

| Ohio sample | addresses | raw hits | keyed hits | keyed, other ZIP only | ZIP has NAD points |
|---|---:|---:|---:|---:|---:|
| parcel situs | 20,000 | 360 (1.8%) | 13,631 (68.2%) | 500 (2.5%) | 19,835 |
| owner mailing (in Ohio) | 20,000 | 1,087 (5.4%) | 15,602 (78.0%) | 437 (2.2%) | 19,925 |

Raw equality almost never holds because the NAD spells street types out in mixed case (`Road`,
`Drive`) where county rolls use USPS abbreviations; the matcher's `street_norm` closes most of
that gap. The misses left were not broken down; plausible causes, not measured: streets the
NAD names differently (route numbers, local names), hyphenated or fractional house numbers,
situs lines with no house number (vacant land), addresses missing from Ohio's file, and lines
in the wrong ZIP (measured: the "other ZIP only" column).

### Points per state, release 24

From the service's per-window statistics over all 99,226,272 rows (2026-12-22). 47 states
and territories; **no points** for HI, MI, MS, NH, NV and PR. Several states are partial (one
or a few local providers, judging by the partner list and point counts: e.g. FL, GA, ID, PA,
SC, SD).

| State | Points | | State | Points | | State | Points |
|---|---:|---|---|---:|---|---|---:|
| TX | 12,089,941 | | KY | 2,446,700 | | MT | 644,458 |
| NY | 6,545,862 | | WI | 2,394,297 | | DE | 562,290 |
| NC | 6,098,300 | | MN | 2,062,744 | | LA | 488,379 |
| OH | 5,544,101 | | OR | 1,942,239 | | ND | 432,847 |
| IL | 4,862,330 | | AR | 1,780,751 | | DC | 429,638 |
| TN | 3,928,493 | | MO | 1,696,514 | | RI | 391,461 |
| VA | 3,867,510 | | IA | 1,586,226 | | VT | 333,610 |
| NJ | 3,754,070 | | OK | 1,483,126 | | AK | 325,379 |
| AZ | 3,709,045 | | UT | 1,477,183 | | WY | 233,411 |
| MA | 3,642,513 | | CT | 1,188,645 | | SC | 212,291 |
| IN | 3,211,396 | | PA | 1,074,485 | | GA | 205,071 |
| WA | 3,037,092 | | NM | 1,042,258 | | ID | 88,785 |
| AL | 2,937,805 | | WV | 1,020,080 | | SD | 85,942 |
| MD | 2,608,917 | | KS | 1,013,293 | | FL | 42,595 |
| CA | 2,534,873 | | NE | 862,288 | | VI | 2,863 |
| CO | 2,531,263 | | ME | 772,912 | |  |  |

### Disk for the whole country

Release 24 has 99,226,272 points. At Ohio's measured sizes:

* Parquet parts: ~45 bytes a row, about **4.5 GB**; the lookup file: ~64 bytes a row, about
  **6.3 GB**. Building it needs the parts and the file at once for each state (or drop parts
  state by state: peak ~6.3 GB plus one state's parts, TX ~0.55 GB).
* From the service: ~49,600 pages, about **28 hours** at Ohio's pace (one request at a time),
  plus ~100 statistics queries to check counts.
* From the text file: 8.5 GB download (it could be streamed and never stored), inflated with a
  Deflate64 decoder (not in Python's standard library: 7-Zip, or a new package for the owner's
  review), 42.1 GB of CSV read once; peak disk the 6.3 GB lookup file, or ~15 GB if the zip is
  stored first.

So a national build needs roughly 7 GB free beyond the 2 GB floor (or ~16 GB to keep the zip);
one state at a time is what fits today.

## Files

* `src/equity/address_points.py`: fetch, build, lookup, status, match-rate, latency.
* `data/address_points/parts/<ST>/` (git-ignored): Parquet parts and `manifest.json`.
* `data/address_points/nad.duckdb` (git-ignored): `points` (sorted by state, ZIP, line key)
  and `meta`.
* `tests/test_address_points.py`: a synthetic NAD-format service and synthetic addresses.
