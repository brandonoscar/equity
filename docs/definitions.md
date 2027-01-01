# Definitions

Every stored category and every derived fact in the database, one line each: what it means
and how it is worked out. The rule for what may be stored (owner decision, 2026-12-01):

1. **Facts:** what a record says, as it says it, with its source.
2. **Derived facts:** numbers, dates and yes/no values that anyone applying the written
   definition to the same rows would get. Each row names its rule, version and the rows it
   used. No opinion words ("good", "suspicious", "nominal", "insider", "lead", "expired").
3. **Searches:** thresholds, rankings and screens (a $30K minimum, "nominal" consideration,
   the buyer's ordering) are saved searches over 1 and 2. They are never stored as data.

Test for a stored category: two people reading its definition would always assign the same
value. If they could disagree, store the inputs and let a search decide.

Legal conclusions (a lien is expired, attached, perfected, reachable, exempt) are never
stored. The dates and the cited statute are, so a search can compare them.

## Categories

### Debt kinds (`config/debt_kinds.yaml`)
Each source has one kind; each kind has three attributes. Claim totals (`people.open_claim_count`,
`open_claim_amount`) leave out the pointer and signal forms `compiled_list`, `loan_record` and
`court_case` (counted in `open_signal_count`); `open_amount` still adds every unreleased debt.
| Attribute | Values | Meaning |
|---|---|---|
| `legal_form` | `court_judgment` | a money judgment entered by a court |
| | `administrative_finding` | liability found by an administrative hearing body |
| | `administrative_order` | an agency order assessing a penalty or debt |
| | `tax_warrant` | a state tax warrant docketed with a judgment's effect |
| | `child_support_warrant` | a state warrant for past-due child support (restricted) |
| | `recorded_lien` | a lien recorded in land records or a lien registry |
| | `recorded_mortgage` | a mortgage or deed of trust |
| | `municipal_charge` | a city charge on a property, not stated to be recorded as a lien |
| | `compiled_list` | a list compiled by an agency (delinquency lists); a pointer to records, not a record of a debt |
| | `court_case` | a case filing or order (foreclosure, housing, eviction), not a money judgment |
| | `loan_record` | a loan program record (charge-offs) |
| `creditor` | `private` / `government` / `any` | who the source's creditors are: only private parties, only government bodies, or either (then read the creditor party) |
| `attaches_to` | `person` / `property` / `both` | whether the debt is stated against a person, a parcel, or either |

Debt kind `eviction` (legal form `court_case`, attaches to the property): a landlord-tenant
eviction record, either a case filing, a notice filed with a rent board, a warrant or writ of
possession, or an executed eviction; the source config and `doc_type_raw` say which. It is
property context (which parcels have landlord-tenant cases, when, who brought them), never a
claim against the tenant: eviction sources store no tenant names and read no match run except
NYC's marshal evictions, which name no party. Never used for tenant screening or any housing
decision (FCRA; CLAUDE.md "Scoring").

Debt kinds `special_assessment` and `utility_lien` (legal form `municipal_charge`, government
creditor, attached to the property): a charge placed against a parcel on the property tax roll
or duplicate. `special_assessment` is a levy for a local improvement or service district
(lighting, sewer, water, road, stormwater, flood or vector control); a row says the levy was
placed, not that it is unpaid (`ca.los_angeles.special_assessment_liens` is the current secured
roll, `oh.clermont.special_assessments` the auditor's assessments by tax year).
`utility_lien` is an unpaid water, sewer, stormwater or trash charge placed against the parcel
served: certified to the tax roll or duplicate, offered in a lien sale, or recorded as a lien,
as the source config says (`oh.clermont.delinquent_utility_assessments`: certified to the
duplicate). Neither kind carries a priority or a deadline; those wait on the owner.

`restricted_kinds`: kinds in a privacy category (child support, medical); now
`child_support_warrant` and `medical_lien` (a lien for unpaid medical care; no source carries
it yet). A medical lien counts as a lien ahead on its parcel and is never a lead signal (the
buyer's answers Q34). Shown on a parcel's lien list only; never in exports, letters or
searches across people: `resolve.restricted_filter` keeps their debts out of every people run,
and the search tooling's filters keep them out of searches (docs/search.md "Restricted debt
kinds").

### Lien status (`lien_status.status`)
| Value | Definition |
|---|---|
| `release_matched` | a recorded release is matched to the lien by a written rule (`mortgage_status`: it cites the lien, or names its borrower on the same lot) |
| `no_release_found` | no release matched, and releases are loaded for the lien's county for its whole life (`record_coverage`; interim rule in `matching/lien_status.py`) |
| `releases_not_loaded` | no release matched, and releases are not loaded for that county and period, so nothing can be said |

Rows: each recorded mortgage per lot it names, and (version 3) each claim whose legal form is
`court_judgment` per parcel its debtor is auto-matched to. For a judgment, `release_matched`
means the claim is released or a statement of release is stored for it (`claim_events`), and
`no_release_found` means its source states a release of some claim on or before this one's
date (coverage by source, not county); otherwise `releases_not_loaded`.

`claims.payoffs` reads `payoffs not checked` on an unreleased Florida debt whose own source states
no release of any claim on or before its date, unless the source is a list its publisher keeps to
what is still owed (`config/payoffs.yaml`, `matching/payoffs.py`); empty otherwise. The lead export,
the intake sheet (notes and lead flags) and the `open_claims` search show it. The debt stays listed.

`release_problem` (yes/no): the matched release cites the lien but was recorded before it.
`statutory_deadline` (date, may be empty) and `deadline_rule_ref`: the last day of the lien's
life under the cited, owner-approved state rule. Empty when no rule is loaded.

### Match level (`match_decision.level`)
| Value | Definition |
|---|---|
| `confirmed` | same normalized name, plus at least one other identifier that agrees (address, parcel, co-owner, registry record, court case, birth date or partial SSN in a filing) |
| `likely` | same normalized name, plus a weaker signal only (same city, same middle initial) |
| `possible` | same normalized name only |
| `rejected` | a person or rule decided the records are different parties |
Each decision stores which fields agreed (`evidence`) and who or what decided.
A run writes one decision per match (`equity.matching.decisions`): a rule's `auto` is `confirmed`, its `review` is `likely`; no rule writes `possible` or `rejected`. `match_decision_log.parquet` keeps every run's decisions append-only: a rule decision a later run no longer makes gets `superseded_at`, and a person's decision is never superseded by a rule.
A person's decision (`equity.match_review`, docs/search.md "Match review") is appended to the same log with `decided_by` (the `--by` given), `decided_at` (the clock, UTC) and `reason`, at any of the four levels; a person's later row on the same pair supersedes the earlier one, and an undo row (`evidence.action` `undo`, `evidence.undoes` the withdrawn id) takes one back. No row is changed after it is written. The count of same-name parties shown beside a pair is display only: it never changes a grade or a level.

### Other stored categories
| Column | Definition |
|---|---|
| `title_vesting.tenancy_form` | the form of ownership the deed or roll states: `entireties`, `joint_survivorship`, `in_common`, `community`, `community_survivorship`, `life_estate`, `remainder`, `trust`, `company`, `estate`, `sole`; `spouses` when it says the owners are married (H/W, ET UX) without naming a form; `unknown` when it states nothing. From a roll's owner string (ingest.title_vesting) one plain name is `unknown`, never `sole`, and `valid_from` is the roll's date |
| `title_vesting.share_stated` | the deed or owner string states the owner's share ("1/2 INT", "UND 1/3", "25%"); `share_pct` is empty otherwise (never an assumed equal split) |
| `debtor_summary.equity_share_est` | `equity_est` times `stated_share_pct`: the share every parcel the debtor is matched to states for the matched owner (latest roll); empty when any parcel states none or the shares differ (never an assumed split) |
| `instrument_terms.amount_basis` | `actual`: the amount is printed in the record; `estimated`: computed from printed numbers, method in `amount_method`; `unknown`: no amount printed |
| `instrument_fact.fact` | a status the source publishes about the instrument, copied as given from `source_field`: `hearing_status` and `hearing_result` (the tribunal's case status and decision), `penalty_imposed` and `paid_amount` (dollars), `compliance_status` (e.g. paid in full, docketed), `charge_description` (the first charge); on eviction sources (debt kind `eviction`) `hearing_status` is the court case status, `hearing_result` the judgment-for party or the disposition, and `compliance_status` the Sheriff's status of the warrant or writ (Received, Executed, Cancelled - Paid, Served...), each as published. On sales files and transfer declarations (V0048): `sale_qualified` (the source's own qualified, arm's-length or valid indicator: Q/U, Yes/No, T/F), `sale_validity` (the source's sale validity or qualification code or text, e.g. 'H-UNQUALIFIED - FORCED SALE', 'LOVE AND AFFECTION SALE'), `parcels_in_sale` (number of parcels the source says the sale conveyed), `multi_parcel_sale` (the source's Y/N flag), `outstanding_mortgage` (Illinois PTAX-203 line 15: dollars of mortgage the property stays subject to, as declared; stored only above 0.00), and `related_party_sale`, `court_ordered_sale`, `sale_in_lieu_of_foreclosure` (PTAX-203 boxes 10b, 10d, 10e; stored only when checked, so no row means unchecked). None says a sale was or was not at arm's length, only what the source said; codes are each source's own and are not mapped to one scale. On building permits, rental licences and short-term rental registrations (V0049): `permit_status` (the permit's, licence's or registration's status: issued, finaled, expired, active...), `work_class` (the source's class or type of work: new, alteration, roof, HVAC...), `square_feet`, `dwelling_units`, `units_added` and `units_removed` (numbers as the source gives them for the work or the registration; `source_field` names the column, e.g. a total, added or project square footage). A 0 the source prints is stored as 0; a blank writes no row. Status and work words are each source's own, not mapped to one list. On land-use cases (V0060: rezonings, site plans, subdivision plats, board of adjustment variances, each an `OTHER` instrument dated by the source's application date): `case_status` (the case's status as printed: Approved, Denied, Withdrawn, Expired, Closed, In Review...), `case_status_on` (the date the source gives for that status), `case_approved_on` (the date in the source's approval-date column, as printed; it is not checked against the status, and Austin prints one on some denied cases), `hearing_on` (the hearing date the source prints), `zoning_from` (the zoning district the source gives as existing on the land; on a variance, the district the property is in), `zoning_requested` (the district the case requests or proposes, never the district a council adopted, which councils often change), `variance_type` (the kind of variance as printed: setback, height, parking...), `lots_proposed` and `units_proposed` (lots and dwelling units the source says the plan proposes); `sale_mortgage`: the dollars of mortgage a sales file lists with the sale (V0062; Maryland SDAT keeps one per transfer), which is not a recorded mortgage and not an open balance: the file names no lender, never says a loan was paid, and a sale without the fact says nothing about a mortgage; `financing_type` (how a state sale return says the purchase was paid for, as in Wisconsin: financial institution, obtained from seller, assumed) and `down_payment` (the dollars it prints as the down payment, stored only above 0.00) (V0063): the price less the down payment is not the loan, since many mortgaged sales print 0.00 and some cash sales print earnest money. Dates are stored as `value_date`, counts as `value_num`, the rest as `value_text`. None says what a case means for the land's value or use, only what the source printed |
| `instrument.legal_desc_raw` (eviction sources) | the premises the case or notice is about, as printed (`property_address` in the source config: street, city, state and ZIP joined); a block-level address ('700 Block Of ...') is kept as text only, with no address row. The tenant living there is never stored |
| `value_estimate.basis` | `assessed`, `appraised`, `market_estimate`, `sale_price`, `broker_opinion`, as the source labels it; never converted or adjusted |
| `judgment_obligor.role` | the capacity in which a party owes a court judgment, as the source prints it: `principal` (named as the judgment's debtor or defendant in its own right, with no other capacity printed), `guarantor`, `co_defendant`, `spouse`, `successor` (each only where the source prints that word), `other` (a printed capacity not in this list). No loaded court prints a capacity, so every row is `principal`; the V0025 vocabulary has no `unknown` role. Which parties are obligors (equity.adapters.obligors): the parties a source names `debtor`; in a court that records only plaintiff and defendant, every defendant of a judgment of type `default`, `money`, `deficiency` or `consent` (the matcher's rule; a final judgment that does not say it awards money, a foreclosure or a possession judgment names none). Per source: IN Hamilton, each debtor of the docket entry; Citrus FL, every PRIMARY defendant (AKA rows are other names); Hillsborough FL cases, the one defendant the style prints ("et al" others are not named); Harris TX district, the one defendant printed; Harris TX JP, the losing side's first and second party (none when the winner cannot be told); FJC IDB (both copies), the first-listed defendant only; EPA judicial cases, the defendants named in a settlement; Polk IA writs and the writ-sale notices (Duval, Palm Beach, Tarrant, Fort Bend), each levied debtor of a money judgment. CourtListener dockets, Hernando FL civil and Alaska civil filings write none: they emit no judgment |
| `judgment_obligor.liability` | `joint_and_several`, `several` or `partial` as the judgment prints it; `unknown` when it prints none (every loaded court). `liable_amount` is a share the judgment prints for that obligor, else empty: the judgment's amount stays on the judgment and is counted once, however many obligors it has |
| release of one obligor | no table has a party column for it: a court docket's "SATISFACTION OF JUDGMENT AS TO <one defendant> [ONLY]" (Citrus FL) is a `judgment_event` `partial_satisfaction` of the judgment, and its text stays in `docket_entry`. The search index reads the name after "AS TO" and marks the obligor with that exact name key `released_on` (search.md, `court_judgments`). No other loaded court prints a release of one defendant |
| `judgment_detail.entry_method` | as the docket states it: `default`, `consent`, `agreed`, `summary`, `trial`, `arbitration_award`, `confession`, `other`, `unknown` |
| `judgment_detail.service_method`, `served_on`, `defendant_appeared` | as the docket shows them, read only where a court config sets the rules (Citrus County FL, `service` in `config/courts_state/fl.citrus.civil.yaml`) and only for a case with one defendant, from entries dated on or before the judgment: `served_on` the first return of service marked served; `service_method` `posting` when that return says posted, `unknown` when it names no method, `publication` when there is no served return and a proof of publication is docketed; `defendant_appeared` true on the defendant's answer, false on a clerk's default with no answer, empty otherwise. Empty never means not served or did not appear |
| `judgment_detail.court_level` | the court's level from its name: `small_claims`, `justice`, `municipal`, `county`, `district`, `circuit`, `superior`, `federal_district`, `federal_bankruptcy`, `administrative`, `other` |
| `claim_holder.holder_type` | as the record shows the holder: `original_creditor` (the plaintiff), `bankruptcy_trustee`, `receiver`, `estate`, `trust`, `government`, `bank` (a registry or FDIC record says so), `individual` / `business` (party kind); `debt_buyer` and `law_firm` only from a published registry or license list; otherwise `unknown` |
| `forced_sale.status`, `surplus_status`, `surplus_claim.result` | as the sale record or court order states them |
| `parcel_geometry.location_method` | where the parcel's point (`lon`, `lat`, WGS84, 7 decimals) came from: `server_centroid` = the point the source's ArcGIS layer returns for `returnCentroid`; `ring_centroid` = the area-weighted centroid of the parcel's polygon rings, computed by the adapter (holes subtract; for a concave or multi-part parcel it can lie off the parcel); `source_point` = a point the source publishes (a point layer, a point column, or latitude/longitude columns), whatever the publisher made it mark. `geom_wkb` holds the polygon only where a config keeps it (docs/sources/parcel-geometry.md) |
| `building_footprint.subtype`, `class` | as the footprint publisher gives them (Overture: `residential`, `commercial`, `outbuilding`...; `house`, `garage`, `church`...); empty when not given |
| `building_footprint.datasets`, `height_dataset` | the datasets the publisher names for the footprint and for its height (`OpenStreetMap`, `Microsoft ML Buildings`, ...); the height's is the one named for `/properties/height`, else the footprint's |
| `building_footprint.footprint_m2`, `centroid_lon/lat` | computed from the published polygon: area on the WGS84 ellipsoid (local tangent-plane projection at the polygon's mid-latitude, shoelace, holes subtracted), area-weighted centroid; `county_fips` is the TIGERweb county containing the centroid |
| `flood_hazard_area.*` | one polygon of FEMA's National Flood Hazard Layer `S_FLD_HAZ_AR`, attributes as FEMA gives them (docs/sources/flood-zones.md). `fld_zone` is FEMA's flood zone code (`A`, `AE`, `AH`, `AO`, `AR`, `A99`, `V`, `VE`, `X`, `D`, `OPEN WATER`, `AREA NOT INCLUDED`...); `zone_subty` its subtype (`FLOODWAY`, `0.2 PCT ANNUAL CHANCE FLOOD HAZARD`, `AREA OF MINIMAL FLOOD HAZARD`, `AREA WITH REDUCED FLOOD RISK DUE TO LEVEE`...); `sfha_tf` FEMA's own flag that the area is in the Special Flood Hazard Area (`T`) or not (`F`); `static_bfe` the base flood elevation printed for the area, in `len_unit` above `v_datum`; `depth` and `velocity` FEMA's depth (zone AO) and velocity; `ar_revert`, `ar_subtrv`, `bfe_revert`, `dep_revert` the zone an AR area reverts to; `study_typ` the study type; `source_cit` FEMA's citation key. Numbers FEMA marks null (-9999, -8888) are empty. `area_uid` = package DFIRM id + `FLD_AR_ID` (a duplicate or missing id adds `-r<record>`). `package_file` / `package_date` = the package file and the date in its name (FEMA's update date of the package). `geom_rings` = the shapefile's rings as `[[[lon, lat], ...], ...]`, 6 decimals, in `coord_datum` (`NAD83` or `WGS84`, from the package's .prj; a projected layer is not loaded), with `vertex_count` and its bounding box. Nothing is reclassified: there is no "risk" column |
| `flood_map_panel.*` | one FIRM panel of the same package (`S_FIRM_PAN`): `firm_pan` the panel number as printed (e.g. `05005C0075E`), `panel_typ` as given, `eff_date` the panel's effective date and `pre_date` its preliminary date (FEMA's 9999-09-09 and 8888-08-08 are empty), geometry as in `flood_hazard_area` |
| `flood_zone_point.*` | derived (rule `flood_zone.point_in_polygon` v1, `equity.flood_zones`): the `flood_hazard_area` polygon containing a point, by the even-odd rule over all of the polygon's rings (holes subtract; an edge counts when one end is above the point's latitude and the other is not, so a point on a boundary falls one way every time). The point is a parcel's `parcel_geometry` point (`subject_kind = parcel`, `point_method` = its `location_method`) or a building's centroid (`subject_kind = building`, `point_method = building_centroid`), compared as stored with no datum shift (NAD83 and WGS84 differ by about 1-2 m in the conterminous US). One row per containing polygon; `in_hazard_area = false` (zone columns empty) when the point is inside the bounding box of at least one loaded package (`packages_searched`) but in none of its polygons, i.e. FEMA's digital map has no polygon there; no row when no loaded package's box covers the point (not checked). `fld_zone`, `zone_subty`, `sfha_tf`, `static_bfe`, `v_datum`, `depth`, `len_unit`, `dfirm_id`, `package_file`, `package_date` are copies of the cited area (`area_row_id`); `firm_pan` / `panel_eff_date` of the `flood_map_panel` containing the point (`panel_row_id`; when several do, the one from the zone's package, then the lowest `panel_uid`) |

### Area-level facts (`area_fact`, `area_boundary`, `point_in_area`; V0039)
Statistics a publisher states for a whole area, copied as published; nothing here describes a
person. No ratio, index, adjustment or score is stored: a rate (renters per unit, filings per
renter household, percent below poverty) is a search dividing two stored measures. Sources and
coverage: `docs/sources/area-facts.md`.

| Column | Definition |
|---|---|
| `geo_type`, `geoid` | the area, by the publisher's code: `state` (2-digit FIPS), `county` (5-digit FIPS), `tract` (11-digit census tract GEOID: state, county, tract), `zcta` (5-digit ZIP Code Tabulation Area, the Census Bureau's area approximation of a ZIP code), `zip` (a 5-digit USPS ZIP code as HUD lists it), `hud_fmr_area` (HUD's 16-character FMR area code, e.g. `METRO10420M10420`, `NCNTY39163N39163`; a non-metropolitan county's code embeds its county FIPS) |
| `parent_geoid` | the area a row is published under when the publisher lists the same geoid under several (a Small Area FMR ZIP under each FMR area it is listed in: `hud_fmr_area` code); empty otherwise |
| `value`, `moe` | the estimate and its margin of error as published (ACS margins are 90 percent); empty when the publisher prints a code instead (`value_code`, `moe_code`). A count, dollar amount or year is never negative, so a negative number in an ACS Summary File cell is a code |
| `value_code`, `moe_code` | the ACS code printed in place of a number, as the Census Bureau defines it: `-666666666` the estimate could not be computed (too few sample observations, or for a median, the median of an open-ended distribution's interval); `-999999999` too few sample cases to display; `-888888888` not applicable or not available; `-222222222` the margin could not be computed (too few sample observations); `-333333333` the median falls in the lowest or upper interval of an open-ended distribution (no margin); `-555555555` the estimate is controlled (no sampling margin). With `-333333333` the `value` is the interval bound the Summary File prints (e.g. `2000001` for a median home value of $2,000,000 or more, `9999` for less than $10,000; `3501` for a median gross rent of $3,500 or more), stored as given |
| `unit` | `count`, `usd` (dollars), `usd_per_month`, `usd_per_year`, `year` (a calendar year), `flag` (1 = the publisher lists the area under the measure, 0 = it lists the area but not under it; a `flag` value is always 0 or 1) |
| `period_start`, `period_end` | the period the statistic describes: an ACS 5-year span (`acs5_2024` = 2020-01-01 to 2024-12-31), a federal fiscal year (FY2026 = 2025-10-01 to 2026-09-30), a calendar month (LSC) |
| `vintage`, `dataset`, `publisher_variable` | the release (`acs5_2024`, `fy2026`, `lsc_<tracker update date>`), the dataset (`acs5`, `hud_fmr`, `hud_safmr`, `lsc_eviction_tracker`) and the publisher's own variable (`B25064_001`, `FMR_2BDR`, `SAFMR_2BR`, `filings_count`) |
| `area_boundary.*` | a published polygon of an area: `tract` from Census TIGER/Line (full resolution, NAD83; `land_m2` / `water_m2` = TIGER `ALAND` / `AWATER`, `intpt_lon` / `intpt_lat` = TIGER's internal point, a point the Bureau places inside the tract), `hud_fmr_area` as HUD's ArcGIS layer serves it (WGS84). `geom_rings` = `[[[lon, lat], ...], ...]`, 6 decimals, with `vertex_count` and bounding box; `vintage` `tiger2024` / `fy2026` |
| `point_in_area.*` | derived (rule `area.point_in_polygon` v1, `equity.area_points`): the `area_boundary` polygon of each `geo_type` and vintage containing a parcel's `parcel_geometry` point, by the even-odd rule of `flood_zone_point` (holes subtract; half-open edges, so a point on a shared boundary falls one way every time), coordinates compared as stored with no datum shift. One row per containing polygon (`boundary_row_id`, `geoid`); `geoid` empty when the point lies inside the extent (bounding box) of the polygons read for the county (`boundaries_loaded` of them) but in none of them; no row when it lies outside that extent. `point_method` is the parcel point's `location_method` |

**ACS 5-year measures** (U.S. Census Bureau, table-based Summary File; the cell named, its
universe, and the Bureau's definition, in brief):
| Measure | Cell | Definition |
|---|---|---|
| `population` | B01003_001 | Total population: people whose usual residence (ACS: current residence) is in the area |
| `median_household_income` | B19013_001 | Median household income in the past 12 months, in the final year's inflation-adjusted dollars (`usd_per_year`): income of the householder and all other people 15 and over in the household, related or not |
| `median_gross_rent` | B25064_001 | Median gross rent of renter-occupied units paying cash rent: contract rent plus the estimated average monthly cost of utilities (electricity, gas, water and sewer) and fuels, where the renter pays them |
| `median_home_value` | B25077_001 | Median value of owner-occupied housing units: the respondent's estimate of what the property (house and lot, mobile home and lot, or condominium unit) would sell for |
| `median_year_built` | B25035_001 | Median year structure built, all housing units |
| `housing_units` | B25002_001 | Housing units (occupied or vacant) |
| `occupied_units` | B25002_002 | Occupied housing units: units where someone usually lives (or is only temporarily absent) at the time of interview |
| `vacant_units` | B25002_003 | Vacant housing units: no one living in the unit at the time of interview, unless its occupants are only temporarily absent |
| `owner_occupied_units` | B25003_002 | Owner-occupied units: the owner or co-owner lives in the unit, even if it is mortgaged or not fully paid for |
| `renter_occupied_units` | B25003_003 | Renter-occupied units: every occupied unit that is not owner occupied, rented for cash or occupied without payment of rent |
| `vacant_for_rent` | B25004_002 | Vacant: for rent |
| `vacant_rented_not_occupied` | B25004_003 | Vacant: rented, not occupied |
| `vacant_for_sale` | B25004_004 | Vacant: for sale only |
| `vacant_sold_not_occupied` | B25004_005 | Vacant: sold, not occupied |
| `vacant_seasonal` | B25004_006 | Vacant: for seasonal, recreational, or occasional use |
| `vacant_migrant_workers` | B25004_007 | Vacant: for migrant workers |
| `vacant_other` | B25004_008 | Other vacant (none of the above: e.g. awaiting repairs, foreclosure, personal or family reasons, abandoned) |
| `poverty_status_determined` | B17001_001 | Population for whom poverty status is determined (excludes people in institutional group quarters, college dormitories, military barracks, and unrelated children under 15) |
| `below_poverty_level` | B17001_002 | Of those, people whose family's (or own) income in the past 12 months is below the poverty threshold for their family size and composition |

**Opportunity Zone measures** (V0040, `us.cdfi.qoz_2018`: the CDFI Fund's list of designated
Qualified Opportunity Zones, `designated-qozs.12.14.18.xlsx`, `dataset cdfi_qoz_2018`,
`vintage qoz_2018`; `geo_type tract`, 2010-vintage tract GEOIDs as published; three rows per
listed tract; a tract not on the list has no row, which is not a stored 0):
| Measure | Source column | Definition |
|---|---|---|
| `qoz_designated` | Census Tract Number | `1` (`flag`): the tract is on the list of census tracts designated as Qualified Opportunity Zones under IRC section 1400Z-1. `period_start` = `period_end` = the date of the IRS notice that published the designation: 2018-07-09 (Notice 2018-48, Internal Revenue Bulletin 2018-28; 8,762 tracts) or 2019-07-15 (Notice 2019-42, IRB 2019-29; tracts `72119130102` and `72137122002`, Puerto Rico) |
| `qoz_contiguous_tract` | Tract Type | `1` when the list's Tract Type is `Non-LIC Contiguous` (designated under section 1400Z-1(e) as a tract contiguous to a low-income community), `0` when it is `Low-Income Community` (section 1400Z-1(c)(1), the section 45D(e) new markets definition) |
| `qoz_eligibility_acs_end_year` | ACS Data Source | the last year of the ACS 5-year estimates the CDFI Fund used for the tract's eligibility (`2015` for `2011-2015`, `2016` for `2012-2016`; `unit year`) |
| `qoz_rural_tract` | Rural QOZ | 2027 list only (`us.treasury.qoz_2027`, vintage `qoz_2027`): `1` when Treasury's workbook says `Rural`, `0` when `Non-Rural`; no row for any other text. The 2027 list's `qoz_designated` rows carry `period_start` = `period_end` = 2027-01-01, the date Treasury states the designations take effect; its tracts are 2020 census tracts |

The 2018 designations use **2010 census tracts**. The 2020 census redrew tracts, so a 2010
GEOID may not exist in 2020 files or may cover a different area. The official crosswalk is the
Census Bureau's 2020-to-2010 tract relationship file (`tract_relationship`, below), which
states shared land and water area and nothing else; no 2020-tract designation is inferred
from it. A parcel's 2010 tract comes from `point_in_area` over `area_boundary` rows of vintage
`tiger2010` (`us.census.tiger_tracts_2010`, TIGER/Line 2010 `tl_2010_<state>_tract10`).

**HUD and LSC measures:**
| Measure | Source | Definition |
|---|---|---|
| `fmr_0br`, `fmr_1br`, `fmr_2br`, `fmr_3br`, `fmr_4br` | HUD FMR (`FMR_0BDR` ... `FMR_4BDR`) | Fair Market Rent for a unit with 0 (efficiency) to 4 bedrooms in the FMR area, for the fiscal year: HUD's estimate of the 40th percentile gross rent (shelter rent plus all tenant-paid utilities except telephone, cable or satellite television and internet) of standard-quality rental units (24 CFR 888.113), `usd_per_month` |
| `safmr_0br`, `safmr_1br`, `safmr_2br`, `safmr_3br`, `safmr_4br` | HUD Small Area FMR (`SAFMR_0BR` ... `SAFMR_4BR`) | the same, calculated by HUD for a ZIP code within a metropolitan FMR area (`geo_type zip`, `parent_geoid` the FMR area), `usd_per_month` |
| `eviction_filings` | LSC Eviction Tracker (`filings_count`) | residential eviction cases filed in the county's courts in the month, as LSC's Civil Court Data Initiative counts them from court records; a filing is a case filed, not an eviction carried out or a judgment |

### Tract relationships (`tract_relationship`; V0040)
The Census Bureau's 2020 Census Tract to 2010 Census Tract Relationship File
(`tab20_tract20_tract10_natl.txt`, `us.census.tract_rel_2020`), one row per pair of a 2020 tract
and a 2010 tract that share land or water, copied as published. It states areas only; no share,
weight or allocation is computed or stored.

| Column | Definition |
|---|---|
| `tract_2020`, `tract_2010` | the 11-digit tract GEOIDs (`GEOID_TRACT_20`, `GEOID_TRACT_10`) |
| `name_2020`, `name_2010` | the tracts' names as published (`NAMELSAD_TRACT_20`, `NAMELSAD_TRACT_10`, e.g. `Census Tract 201`) |
| `arealand_2020`, `areawater_2020`, `arealand_2010`, `areawater_2010` | each whole tract's land and water area in square meters (`AREALAND_TRACT_20` ...) |
| `arealand_part`, `areawater_part` | the land and water area, in square meters, that the two tracts share (`AREALAND_PART`, `AREAWATER_PART`); 0 when they touch only on water or only on land |
| `relationship_vintage` | `rel2020` |

### Environmental sites and designations (`env_site`, `env_site_boundary`, `wetland_area`, `point_in_env_area`; V0040)
Facts EPA and the U.S. Fish and Wildlife Service publish about places: what a site or facility
is, where, its status and dates, and the counts EPA states. Nothing is reclassified, weighted
or turned into a risk label; no buffer or "near" distance is stored. A distance from a parcel to
a site is a search computing it from the stored coordinates (in meters). Sources, coverage
and sizes: `docs/sources/environment-designations.md`.

**`env_site`**: one row per site or facility per program.
| Column | Definition |
|---|---|
| `program` | which EPA list the row is from: `superfund_npl` (the Superfund National Priorities List, sites proposed, final and deleted, `us.epa.npl_sites`), `brownfield_acres` (brownfield properties in EPA's ACRES grant-tracking system as published in the Cleanups in My Community Sites layer, `us.epa.cimc_brownfields`), `echo_facility` (facilities in EPA's ECHO Exporter, `us.epa.echo.facilities`) |
| `program_site_id`, `site_uid` | the program's id (NPL: the 12-character EPA site id; brownfields: `BF_PROPERTY_ID`; ECHO: the FRS registry id, or for a row with none, its first program id as `<column>:<id>`, e.g. `NPDES_IDS:HI0000000`); `site_uid` = `program:program_site_id` |
| `registry_id` | EPA's Facility Registry Service id as published (brownfields, ECHO); the FRS id links program records for the same place, so two rows with one `registry_id` are one facility as EPA links it |
| `epa_id` | the 12-character EPA (SEMS/CERCLIS) site id (NPL) |
| `site_name` | the name as published (NPL `Site_Name`, brownfields `PRIMARY_NAME`, ECHO `FAC_NAME`); facilities and sites, not people |
| `street`, `city`, `state_code`, `zip5` | the location address as published (`state_code` the USPS code; NPL publishes the full state name, mapped to its code; `zip5` the first five digits) |
| `county_fips`, `county_name` | the 5-digit county FIPS (ECHO: `FAC_FIPS_CODE`; NPL and brownfields: the published county name matched to the Census county list for the state, empty when it does not match one exactly) and the county name as published |
| `lon`, `lat`, `coord_datum` | the published point in decimal degrees (NPL `Longitude`/`Latitude`, brownfields `LONGITUDE`/`LATITUDE`, ECHO `FAC_LONG`/`FAC_LAT`: NAD83 per ECHO's column guide); a 0,0 or out-of-range pair is empty |
| `coord_method`, `coord_reference_point`, `coord_accuracy_m` | ECHO's description of how the point was determined (`FAC_COLLECTION_METHOD`), what it marks (`FAC_REFERENCE_POINT`, e.g. a plant entrance or the center of a facility) and EPA's estimate of its accuracy in meters (`FAC_ACCURACY_METERS`) |
| `status` | the program's status as published: NPL `Status` (`NPL Site`, `Proposed NPL Site`, `Deleted NPL Site`); ECHO `FAC_COMPLIANCE_STATUS` (below); empty for brownfields |
| `npl_hrs_score` | the site's Hazard Ranking System score as published (`Site_Score`; EPA proposes a site with a score of 28.50 or more, 40 CFR 300 App. A) |
| `npl_proposed_on`, `npl_listed_on`, `npl_construction_completed_on`, `npl_noid_on`, `npl_deleted_on` | the dates EPA publishes for the site: proposed to the NPL (Federal Register), listed final, construction completion, Notice of Intent to Delete, deleted from the NPL |
| `npl_partial_deletion` | `Yes` when EPA lists the site as having had part of it deleted from the NPL, else `No` (EPA's link markup removed) |
| `bf_property_name` | the property name in ACRES (`BF_PROPERTY_NAME`) |
| `bf_assess_ind`, `bf_cleanup_ind`, `bf_rlf_ind` | `Y` when EPA's layer marks that a brownfield assessment, a cleanup, or a Revolving Loan Fund cleanup was funded at the property; empty otherwise (as published; empty is not a stated "no") |
| `bf_ic_code` | institutional controls at the property as published: `Y` in place, `N` none, `U` unknown |
| `bf_ready_for_reuse_ind` | `Y` when ACRES reports the property ready for anticipated use, `N` otherwise, as published |
| `cimc_refreshed_on` | the layer's own data refresh date (`DATA_REFRESH_DT`) |
| `echo_active_flag`, `echo_major_flag`, `echo_federal_flag` | ECHO's Y/N flags: an associated CAA, CWA, RCRA or SDWA permit is active (`FAC_ACTIVE_FLAG`); the facility is designated major under a program (`FAC_MAJOR_FLAG`); it is a federal facility (`FAC_FEDERAL_FLG`) |
| `echo_programs`, `echo_program_ids` | the programs ECHO flags for the facility (`CAA` air, `CWA` NPDES water permits, `SDWA` drinking water, `RCRA` hazardous waste, `TRI` Toxics Release Inventory, `GHG` greenhouse gas reporting; from the `*_FLAG` columns) and the program ids published, each as `<column>:<id>` (e.g. `NPDES_IDS:OH0000000`) |
| `inspection_count`, `last_inspection_on` | inspections and compliance evaluations under CAA, CWA and RCRA in the last five years (20 completed quarters plus the current one), and the date of the most recent one (`FAC_INSPECTION_COUNT`, `FAC_DATE_LAST_INSPECTION`) |
| `informal_action_count`, `last_informal_action_on` | informal enforcement actions and notices of violation in the last five years, and the most recent one's date (`FAC_INFORMAL_COUNT`, `FAC_DATE_LAST_INFORMAL_ACTION`) |
| `formal_action_count`, `last_formal_action_on` | formal enforcement actions addressing the facility in ICIS-Air, ICIS-NPDES, SDWIS and RCRAInfo, and the most recent one's effective date (`FAC_FORMAL_ACTION_COUNT`, `FAC_DATE_LAST_FORMAL_ACTION`; ECHO counts the last five years) |
| `penalty_count`, `total_penalties_usd`, `last_penalty_on`, `last_penalty_usd` | penalties assessed in the last five years, their total in dollars, and the most recent penalty's date and amount, as ECHO counts them (`FAC_PENALTY_COUNT`, `FAC_TOTAL_PENALTIES`, `FAC_DATE_LAST_PENALTY`, `FAC_LAST_PENALTY_AMT`; ECHO's column guide says which program systems each includes) |
| `qtrs_with_nc` | of the last 12 calendar quarters, how many the facility was in noncompliance, significant noncompliance or high-priority-violation status in any program (`FAC_QTRS_WITH_NC`) |
| `programs_with_snc` | how many of CAA, CWA, SDWA and RCRA have the facility in serious violation status (`FAC_PROGRAMS_WITH_SNC`) |
| `compliance_status` | ECHO's overall compliance status as published (`FAC_COMPLIANCE_STATUS`: `No Violation Identified`, `Violation Identified`, `Violation`, `Significant Violation`, `Inactive`, `Unknown`, or empty when ECHO has no current status) |
| `snc_flag` | ECHO's Y/N flag (`FAC_SNC_FLG`): a CAA high priority violator, CWA significant noncomplier, RCRA significant noncomplier or SDWA serious violator in the most recent data |
| `fec_case_ids`, `fec_case_count`, `fec_last_case_on`, `fec_total_penalties_usd` | federal enforcement cases in EPA's ICIS for the facility: every case number listed (`FEC_CASE_IDS`), and the number, latest date and total assessed penalties of those in the last five years (`FEC_NUMBER_OF_CASES`, `FEC_LAST_CASE_DATE`, `FEC_TOTAL_PENALTIES`). The judicial cases themselves are `us.epa.echo.judicial_cases` |
| `naics_codes`, `sic_codes` | the industry codes ECHO lists for the facility |

**`env_site_boundary`**: one row per published Superfund site polygon (`us.epa.npl_boundaries`,
EPA's National NPL Superfund Site Boundaries layer); a site can have several (the whole site,
an operable unit, the extent of contamination...). `boundary_uid` = `EPA_ID:OBJECTID`;
`site_uid` = `superfund_npl:<EPA id>` (joins `env_site`). `feature_class`, `feature_type`
(e.g. `Comprehensive Site Area`, `Current Ground Boundary`, `Extent of Contamination`, `OU
Boundary Aggregation`), `feature_name` and `feature_source` (who drew it) are EPA's
`SITE_FEATURE_*` columns; `npl_status_code` EPA's NPL status code as given (`F` final, `D`
deleted, `P` proposed, `N` not on the NPL, and other codes EPA uses); `federal_facility_code`
EPA's Y/N federal facility determination; `last_changed_on` and `created_on` the polygon's
change and creation dates; `gis_area` and `gis_area_units` the area EPA states, in its units.
`geom_rings` = `[[[lon, lat], ...], ...]` in WGS84 as the service returns it with 6 decimals,
with `vertex_count` and bounding box (`xmin`, `ymin`, `xmax`, `ymax`). EPA's contact name,
telephone and email columns are not loaded.

**`wetland_area`**: one row per USFWS National Wetlands Inventory polygon (`us.fws.nwi`, the
Wetlands MapServer layer). `wetland_uid` = the layer's GlobalID (upper case, no braces);
`attribute` = the Cowardin classification code as published (e.g. `PFO1A`: system `P`
palustrine, class `FO` forested, subclass `1`, water regime `A`; FWS's code table decodes it);
`wetland_type` = FWS's grouping as published (`Freshwater Emergent Wetland`, `Freshwater
Forested/Shrub Wetland`, `Freshwater Pond`, `Estuarine and Marine Wetland`, `Estuarine and
Marine Deepwater`, `Lake`, `Riverine`, `Other`); `qaqc_code` and `acres` as published;
`fetch_county_fips` = the county whose bounding box the polygon was fetched for (a polygon
in several counties' boxes can be fetched for each; readers keep one row per `wetland_uid`). Geometry as in
`env_site_boundary`. An NWI polygon is a mapped wetland or deepwater habitat from imagery;
FWS states it is not a jurisdictional (regulatory) wetland determination.

**`point_in_env_area`** (derived, rule `env.point_in_polygon` v1, `equity.env_points`): the
`env_site_boundary` polygon (`layer` `npl_site_boundary`) and the `wetland_area` polygon
(`layer` `nwi_wetland`) containing each parcel's `parcel_geometry` point, by the even-odd rule
of `flood_zone_point` (holes subtract; half-open edges), coordinates compared as stored with
no datum shift. One row per containing polygon (`feature_uid`, `feature_row_id`,
`feature_source_id`; `site_uid` for NPL, `attribute` and `wetland_type` for NWI, copied from
it); one row with `feature_uid` empty when the point lies inside the extent of the polygons
read for the county (`features_loaded` of them) but in none; no row when it lies outside
that extent (not checked). `point_method` is the parcel point's `location_method`. No
distance, buffer or nearness is computed.

### Oil and gas wells (`oil_gas_well`, `parcel_well_distance`; V0041)
Wells as each state regulator (and the USGS orphaned well database) publishes them, one row per
record of one layer; nothing is inferred about a well or a parcel. A well's type and status are
the publisher's own words (they differ by state; `status_code` keeps the code beside the text).
No near / far, risk or nuisance label is stored: a search chooses its own distance. Sources,
coverage and what is not loaded: `docs/sources/wells-minerals.md`.

| Column | Definition |
|---|---|
| `well_uid` | `publisher_layer` + `:` + the publisher's own key for the record (API number, permit number, KGS or USGS record id, per `config/wells/<source>.yaml` `uid`); a second record under one key in one fetch gets `#<object id>` |
| `publisher_layer` | the config's name for the layer or list the row comes from (`conventional`, `unconventional`, `orphan_wells`, `dowdb_2026`, ...) |
| `state`, `county_fips`, `county_name` | the well's state (postal code; for the USGS rows, the state the row names); the county's 5-digit FIPS code read from the published county name, a county code, or the API number's county digits (Texas, Montana: API county codes are FIPS county codes), empty when it cannot be read; `county_name` as published |
| `api_raw`, `api10` | the identifier the publisher prints, and the 10-digit API well number in it (2-digit state code of API Bulletin D12A, 3-digit county, 5-digit sequence; directional and event suffixes dropped). Read as: the first 10 digits of a 10-14 digit number; an 8-digit county-and-sequence number prefixed with the state code where the config says the publisher drops it (PA, TX); an integer that lost its leading zero padded back to 14 digits (USGS). Empty when the result's state code is not the well's state's, or the USGS row's identifier is a state permit or reference number (`primary_identifier_type` other than `API`) |
| `permit_number`, `well_name`, `well_number`, `lease_name`, `field_name` | as published; well and lease names are often a landowner's or lessor's name (pseudonymized in fixtures) |
| `operator_name`, `operator_id` | the operator (or, where the publisher keeps only that, the original operator) and the publisher's operator number, as published |
| `well_type`, `well_type_code` | the publisher's well type text and code (oil, gas, injection, dry hole, storage, ... in that state's words) |
| `status`, `status_code`, `status_date` | the publisher's status text and code (active, plugged, inactive, permitted location, orphan, ... in that state's words) and the date the publisher gives for it (USGS: `StatusDate` in its notes, printed for few rows) |
| `orphan_list` | `orphaned`: the publisher lists the well on its orphan list or as orphaned (a layer that is only orphan wells, or the exact status values in the config's `orphan_values`: PA `DEP Orphan List`, OH `Orphan Well - Ready` / `Orphan Well - Pending`, OK `OR`, every USGS row and every Texas RRC 'Orphan Wells' row). `abandoned`: the publisher's status says abandoned in the state's orphan sense (PA `DEP Abandoned List`, `Abandoned`: an unplugged well with no responsible operator found). Empty otherwise, including plugged-and-abandoned wells, whose status is kept in `status` |
| `orphan_program_status` | Ohio's Orphan Well Program status for the well as ODNR publishes it (e.g. `Referred`), empty elsewhere |
| `permit_date`, `spud_date`, `completion_date`, `plug_date` | dates as published (permit issued, drilling began, completed, plugged; Utah `plug_date` = DOGM's abandonment date); the placeholder dates a config names (`null_dates`, e.g. PA `1800-01-01`) are stored empty |
| `last_production_date`, `last_production_year` | the last date or year the publisher reports production for the well (Ohio: `Last_Nonzero_Production_Year`, the last year with non-zero reported oil or gas) |
| `cum_oil_bbl`, `cum_gas_mcf`, `cum_water_bbl` | cumulative production as the publisher totals it (barrels of oil, thousand cubic feet of gas, barrels of water; Utah) |
| `total_depth_ft` | total (drilled) depth in feet as published |
| `well_config`, `unconventional` | well configuration as published (vertical, horizontal, directional, or its code), and Pennsylvania's unconventional-well indicator (a well in a shale formation completed with hydraulic fracturing, 58 Pa.C.S. 3203) |
| `mineral_lease_type` | the kind of mineral lease the publisher says the well is on, as published (Utah `LeaseType`: Federal, Indian, State, Fee) |
| `mineral_owner_type`, `federal_mineral_rights`, `surface_owner_type` | ownership USGS attached to orphaned wells, as published: the kind of subsurface (mineral) owner (`federal`, `state`, `fee`, `private`; empty for most rows), the federal mineral rights held (`all`, `none`, ...), and the surface managing agency or `undetermined`; Utah `SurfaceOwner` (Federal, State, Fee, Indian) likewise. Kinds only: no owner is named |
| `lon`, `lat`, `location_method`, `source_srid` | the publisher's point as its map service returns it in WGS84 (`service_point`), rounded to 7 decimals; `source_srid` the layer's own spatial reference; empty when the publisher has no point (or 0, 0) |
| `parcel_well_distance.*` | derived (rule `well.nearest_in_county` v1, `equity.well_distance`): for each parcel's `parcel_geometry` point and each well source with a point in the parcel's county, `nearest_distance_m` = the great-circle (haversine) distance in meters on a sphere of radius 6,371,008.8 m to the nearest of the source's wells whose `county_fips` is the parcel's county (`wells_searched` of them; ties to the lower well row_id), citing that well (`nearest_well_row_id`, `nearest_well_uid`, `nearest_api10`); the same for the nearest well with an `orphan_list` value (`nearest_listed_*`, empty when `listed_wells_searched` is 0). Wells across the county line are not searched. Coordinates compared as stored, no datum shift. `wells_in_parcel` counts the wells searched lying inside the parcel's polygon by the even-odd rule, only where `parcel_geometry` keeps the polygon (`polygon_kept`), empty otherwise. `point_method` is the parcel point's `location_method`. A parcel in a county where the source has no well point gets no row |

### Substations and the PJM queue (`facility`, `rule_output`; P39)
Context for a developer-sale screen only, never a ranking signal: no near / far label is
stored and no score reads these rows. Sources, licences and access: `docs/sources/substations-pjm.md`.
OSM rows carry the attribution "© OpenStreetMap contributors, ODbL 1.0".

| Column / fact | Definition |
|---|---|
| `facility` with `facility_kind = 'substation'` | one OpenStreetMap element (node, way or relation) tagged `power=substation`, as the Overpass API returned it for a state query (`us.osm.power_substations`); `facility_uid` = `osm:<type>/<id>` (the OSM element), `facility_name` and `operator_name` = its `name` and `operator` tags, `sector` = its `substation` tag (OSM's own type: transmission, distribution, minor_distribution, industrial, traction, converter, ...), `latitude` / `longitude` = the node's coordinates or, for a way or relation, the centre of its bounding box as Overpass returns it (`out center`; not an area-weighted centroid), rounded to 7 decimals, empty when none is printed; `valid_from` = the UTC date of the answer's `timestamp_osm_base` (the date of the extract); `jurisdiction` = the state FIPS of the query that returned it (the first alphabetically when two did); `county_fips` empty. Every other tag (voltage, ref, ...) is in the raw record only |
| `facility` with `facility_kind = 'interconnection_request'` | one request in PJM's interconnection queue export (`us.pjm.interconnection_queue`), as PJM prints it: `facility_uid` = `pjm-queue:<queue number>`, `facility_name` = the project name, `county_fips` = the FIPS code of the county PJM names in its state (empty when PJM names several counties or a name the Census county list does not hold), `sector` = PJM's fuel, `capacity_mw` = PJM's "MW Energy" (the energy injection the request asks for), `valid_from` = PJM's submitted date (the saved file's date when none is printed), `valid_to` = PJM's withdrawal date when printed and not before `valid_from`. PJM's status, in-service dates, transmission owner and other MW columns are in the raw record only |
| `parcel_substation_distance` (`rule_output.rule_id`) | derived (v1, `equity.substation_distance`), one row per parcel `parcel_geometry` point and substation source, `subject_kind` parcel: `result.nearest_distance_m` = the great-circle (haversine) distance in meters on a sphere of radius 6,371,008.8 m from the parcel point to the nearest current substation point of the source, rounded to 0.1 m, searching every state the source loaded (`substations_searched`, `state_fips_searched`; substations deduplicated by `facility_uid`, latest `valid_from`); ties to the lower facility row id; coordinates compared as stored, no datum shift. The row cites the substation (`nearest_facility_row_id`, `nearest_facility_uid` = the OSM element, `nearest_substation_tag`) and `extract_date` (that substation's `valid_from`). A parcel whose state the source did not load gets no row. `point_method` is the parcel point's `location_method` |
| `pjm_queue_county_count` (`rule_output.rule_id`) | derived (v1, `equity.substation_distance`), one row per county and queue source when at least one request of the loaded file names the county, `subject_kind` county: `requests` = the requests (deduplicated by `facility_uid`) whose `county_fips` is the county; `with_withdrawal_date` / `without_withdrawal_date` = of those, how many PJM prints a withdrawal date for and how many it does not; `mw_energy_without_withdrawal_date` = the sum of MW Energy of the latter (`without_withdrawal_date_no_mw` of them print none); `without_withdrawal_date_by_fuel` = the latter per fuel as printed. A request without a withdrawal date is not thereby "active": PJM's status words are not stored as a column (proposed DDL in the source doc). Requests naming several counties are in no county's count |

### HMDA loans (`hmda_loan`, `mortgage_loan_candidate`; V0050)
Loan records as the FFIEC HMDA Data Browser publishes them (originated loans, loan-term columns
only; `docs/sources/hmda.md` lists what is never loaded). The file names no borrower and no
property. Codes are the publisher's, as published: the meanings below are the FFIEC's
(https://ffiec.cfpb.gov/documentation/publications/loan-level-datasets/lar-data-fields); 1111
means the institution is exempt from reporting the field.

| Column | Definition |
|---|---|
| `loan_uid` | `activity_year:county_fips:` + the first 16 hex characters of the SHA-256 of the row's loaded columns as published; `:2`, `:3`, ... added when identical rows repeat in one file |
| `activity_year` | the year of the action taken (for an origination, the closing year) |
| `lei`, `respondent_name` | the reporting institution's Legal Entity Identifier, and its name for that LEI and year from the Data Browser's filers list (empty when the list does not name the LEI) |
| `state`, `county_fips`, `census_tract`, `tract_vintage` | the property's state, county and 11-digit census tract as published (tract empty when published NA); `tract_vintage` `2010` for activity years 2018-2021, `2020` from 2022, as the FFIEC geocodes them |
| `action_taken` | 1 = loan originated (the only value loaded) |
| `purchaser_type` | 0 not sold in the year, 1 Fannie Mae, 2 Ginnie Mae, 3 Freddie Mac, 4 Farmer Mac, 5 private securitizer, 6 commercial or savings bank, 71 credit union / mortgage company / finance company, 72 life insurance company, 8 affiliate, 9 other |
| `loan_type` | 1 conventional, 2 FHA, 3 VA, 4 USDA RHS or FSA |
| `loan_purpose` | 1 home purchase, 2 home improvement, 31 refinancing, 32 cash-out refinancing, 4 other, 5 not applicable |
| `lien_status` | 1 first lien, 2 subordinate lien |
| `reverse_mortgage`, `open_end_line_of_credit`, `business_or_commercial_purpose`, `negative_amortization`, `interest_only_payment`, `balloon_payment`, `other_nonamortizing_features` | 1 yes, 2 no (1111 exempt) |
| `hoepa_status` | 1 high-cost mortgage, 2 not high-cost, 3 not applicable |
| `construction_method`, `occupancy_type`, `total_units` | 1 site-built, 2 manufactured; 1 principal residence, 2 second residence, 3 investment property; units as published (`1`-`4`, `5-24`, ... `>149`) |
| `manufactured_home_secured_property_type`, `manufactured_home_land_property_interest` | the FFIEC codes (1 home and land, 2 home only, 3 not applicable; 1 direct ownership, 2 indirect, 3 paid leasehold, 4 unpaid leasehold, 5 not applicable) |
| `derived_loan_product_type`, `derived_dwelling_category` | the Data Browser's own labels from loan type and lien, and from construction and units (e.g. `Conventional:First Lien`, `Single Family (1-4 Units):Site-Built`) |
| `loan_amount` | as published: the midpoint of the $10,000 interval holding the amount (a $487,500 loan is published 485000) |
| `interest_rate`, `rate_spread`, `loan_to_value_ratio`, `loan_term`, `intro_rate_period`, `prepayment_penalty_term`, `property_value` | as published (percent; percentage points over the average prime offer rate; percent; months; months; months; dollars, the midpoint of its $10,000 interval); empty where the file says NA or Exempt |
| `dataset` | `ffiec_data_browser`: the Data Browser's current dataset for the year |
| `mortgage_loan_candidate.*` | derived (rule `hmda.loan_candidate` v1, `equity.hmda_candidates`): for each current MORTGAGE or DEED_OF_TRUST whose `jurisdiction` is the county and with at least one lender or beneficiary party, every loaded `hmda_loan` of the county that passes every test: (1) `activity_year` is the year of `executed_on` when the document states it, else of `recorded_on`, or the year before when recorded in January or February (only years loaded for the county are searched: `years_searched`); (2) `lender_key(respondent_name)` equals `lender_key` of a lender or beneficiary party's `raw_name` (`lender_keys`), where `lender_key` = upper case, a trailing `NATIONAL ASSOCIATION` made `NA`, then the matcher's `org_key` and `org_loose`; (3) when `principal_amount` is above zero, `loan_amount` = floor(principal_amount / 10,000) x 10,000 + 5,000; (4) when a parcel of the document (`instrument_parcel`) has a `point_in_area` tract of the vintage the loan's year uses, the loan's `census_tract` is one of them (2018-2021: the parcel's tiger2010 tract, else a 2010 tract the Census relationship file pairs with its 2020 tract), and a loan with no tract fails. `tract_basis` is the weakest test used over the years searched (`tract`, `tract_2010_overlap`, `county` = no tract test); `parcel_tracts` lists the parcel tracts as `vintage:geoid`. One row per (document, candidate) for 1 to 10 candidates, with the HMDA row cited (`loan_row_id`, `loan_uid`) and its terms copied; one row with no loan for 0 or more than 10. `candidates` counts the loans that pass; `loan_candidate_of` counts the documents of the run a listed loan passes for. A candidate is never a fact about the borrower or the document |

### Lender named on the tax roll (`parcel_lender_listing`; V0061)
The bank, mortgage company or tax service a parcel's tax or assessment roll names, one row per
parcel, as published. Rolls keep it so the bill reaches whoever pays it out of a mortgage escrow
account. It is **not a recorded mortgage**: the roll prints no amount, date, borrower or document
number, so it never enters net equity or a lien stack. No row means the roll names nobody, which
is not "no mortgage": an owner can have a mortgage and pay the taxes directly. The name is
usually the company that pays taxes for the lender, not the lender.

| Column | Definition |
|---|---|
| `listed_as` | the published value (runs of spaces made one) |
| `code_name` | the name a published official code book gives the code in `listed_as` (New Jersey: the Department of Community Affairs' Bank Billing Code Book), else empty |
| `listing_kind` | `tax_service`: contains a company name in `config/lender_listings.yaml` `tax_service_names` (CoreLogic / Cotality, Lereta, ...) or contains "TAX SERVICE". `lender_name`: any other name with one of its `lender_words` (bank, savings, credit union, mortgage, loan, ...) and none of its `not_lender_phrases` (land bank, ...). With a code book (New Jersey) the kind is the listed name's: `tax_service` when the book marks it 'Real Estate Tax Service' or the name matches as above, otherwise `lender_name`. `code`: a code with no published name, and the value is not a tax service's name (New York: each town's own codes; a run of nines may be a town's "other bank"). `none_stated`: the publisher says there is no lender (Cuyahoga `NO LENDER`). `other_name`: any other name; often the owner, a manager or a public body that gets its own bill, and sometimes a lender whose name has none of the words |
| `source_field` | the publisher's column (`BANK-CODE`, `lender`, `MORTGAGE_COMPANY`, `MORTGAGECO`, `bank`) |
| `tax_year` | the roll year the source gives, else empty |
| `observed_on` | the first date we saw this value; a changed value supersedes the row |

Values that only fill the column (zeros, `NONE`, "UNDELIVERABLE TAX BILL"; each config's `filler`)
give no row. Sources: `nj.treasury.modiv_lenders`, `ny.local_rolls.parcels`, `oh.cuyahoga.parcels`, `oh.stark.parcels`,
`dc.statewide.parcels`; what each publisher says about its column is in its config. A search for
parcels whose roll names a lender while no open mortgage is loaded is a search, not a stored flag.

### Tax-sale stages (`tax_sale_event`; V0006)

What a tax-sale list loaded as a lien source (`tax_sale_events` in its `config/liens/` file,
`equity.adapters.tax_sale_events`) prints about where a parcel stands in the tax-sale process.
One row per stage the list prints, per parcel, per distinct date, tax year, certificate and
printed status of the list's row (`record_key`). Nothing is computed: no date from a year, no
deadline from a statute, no balance from interest rules.

| Column | Definition |
|---|---|
| `status_raw` | the stage, then `: ` and the list's own status text when it prints one (`certificate_sale: REDEEMED`, `offered: 90 Day Notice`, `adjudicated: AJ`). Stages: `delinquent` (on a delinquent tax list or defaulted roll), `certified` (certified delinquent), `certificate_sale` (a tax lien certificate sold to a bidder, or the list's sale result), `struck_off` (no bid: the certificate or parcel struck off to the county or state), `deed_application` (a tax deed applied for), `deed_sale` (the parcel sold at a tax deed or forfeited land sale), `deed_issued` (a tax deed issued, to a buyer or the state), `redeemed`, `forfeited` (forfeited to the county, state or treasurer), `adjudicated` (adjudicated to a Louisiana parish or city), `offered` (on the list for an upcoming lien, deed or land sale) |
| `event` | `listed_delinquent`, `certified_to_auditor`, `sold`, `deed_issued`, `redeemed` when the list prints the stage's own date; `status_reported` when it prints none (the row is dated the list's own date, or the day it was read: the list, as of that date, shows the parcel at that stage; `delinquent` keeps `listed_delinquent`) and for stages with no event value of their own (`struck_off`, `deed_application`, `forfeited`, `adjudicated`, `offered`) |
| `event_date` | the stage's date as printed; a bare year is not a date, so a list printing only a sale year writes no dated sale. Never after the day the list was read |
| `amount` | the amount the list prints with the stage, as printed: owed or redeemable (`delinquent`, `forfeited`, `offered`, `struck_off` face amount), paid by the buyer (`certificate_sale`), paid to redeem (`redeemed`). Los Angeles County's defaulted roll: `Redemption_Amount`, the amount to redeem as the roll computes it for its `Compute_MonthYear` |
| `tax_year` | the tax year the list prints for the stage |
| `certificate_no` | the certificate, sale or bid number the list prints |

No loaded list prints a redemption deadline per row. A migration would give `tax_sale_event`
the event values `forfeited`, `adjudicated`, `offered`, `struck_off` and columns
`redemption_deadline` (as printed), `redemption_amount` and `amount_as_of`, so these can move
out of `status_raw` and `amount`.

### Tax balance history (`data/derived/tax_balances/`, `equity.tax_balances`)

The amount each delinquent-tax or tax-lien listing (debt kind `tax_delinquency` or
`tax_lien`) showed in each dated snapshot of its source: `amount` is `principal_amount` as
printed on that snapshot date; `previous_amount` the source's snapshot just before, when the
listing was on it; `amount_change` the difference of the two printed amounts. `on_list` is
false on the first snapshot a listing is missing from after being on the one before; nothing
says why it dropped. Balances between snapshots are not estimated.

### Registry role history (`business_role.valid_to`; `equity.registry_history`)

Rule `registry_history.last_seen` v1. A business registry build replaces the last one, so the
lake holds only the roles the latest build read. After each build of a registry
(`registry_history.registry_sources()`: `config/business/*.yaml` and `dc.dlcp.business`),
`snapshot` keeps a dated copy of its `business_role` rows and their holders' `party` rows
(`_snapshots/<date>/`; `equity.refresh finish` does it for a registry with a refresh rule, by
hand otherwise). With two or more snapshots, `lake` writes
`<source>/business_role/role_history.parquet` and `<source>/party/role_history.parquet`.

| Column | Definition |
|---|---|
| role | (`sos_id`, `party_id`, `role`) of the registry; `party_id` is fixed by source, entity id, role and cleaned printed name, so a holder whose printed name changed is another party |
| rows written | each role some snapshot listed and the latest snapshot does not, as the last snapshot that listed it had the row (title, `valid_from`, provenance of that build's fetch), with its holder's party row when the latest snapshot lists that holder in no role |
| `valid_to` | the day the last snapshot listing the role read it from the registry (`retrieved_at`, UTC date), unless the registry printed one. It is the last day the role was seen listed, not the day it ended: the role ended, if it did, between that day and the next snapshot, and nothing says why it is no longer listed. With fewer than two snapshots nothing is written |

The search index loads every `business_role` row with a `valid_to` as the supplement
`role_last_seen`; `--show` prints it as `role_valid_to` beside the role.

### Colorado charity people (`co.sos.charity_people`; `equity.adapters.co_charity_people`)

Who runs or acts for an organization in Colorado's charity register. The state prints everyone
named in every filing; one `business_role` is stored per person, role and organization, on the
organization's `co.sos.charities` row (`sos_id` = `CO-CHAR:<entity id>`).

| Column | Definition |
|---|---|
| `role` | `registered_agent` for the register's person type REGAGNT; for the others the printed title, read as for Form 990 officers: an office is `officer`, a board seat `director`, anything else `other`; the board's chair (BODCHR) without such a title is `director` |
| `title` | as printed in the last filing that names the person in that role |
| `valid_from` | the day the register approved the first filing that names the person in that role (the day of reading when the filing has no date) |
| `valid_to` | the day it approved the organization's first later filing that lists people and not this one; empty while the last such filing names them. The role ended, if it did, some time before that day. Someone who left and came back has one role over the whole time |

### Business name changes (`co.sos.name_changes`, `ct.sos.name_changes`; `equity.adapters.name_changes`)

A name change as the state's open-data filing history prints it, stored as `business` rows
keyed by the registry's own entity id (the `sos_id` of `co.sos.business` / `ct.sos.business`),
so every name an entity filed under reaches it. Colorado: the Business Entity Transaction
History filings whose type changes or corrects the entity name (Entity Name Change, Statements
of Change or Correction of the entity or true name) or whose comment says "change of entity
name", "changed entity name" or "correction of entity name"; the new name is the filing's
`name`, the old name is printed only on Entity Name Change rows (the comment) and in comments
"Change of entity name from <old>"; the filing id (`transactionid`) is in `record_key`
(`<entity id>@<transaction id>`). Connecticut: the Business Registry Name Change History (old
name, new name, date; no filing id: `record_key` is `<entity id>@<date>`).

| Column | Definition |
|---|---|
| `status` `name change: new name` | `name` = the new name as printed; `valid_from` = the date the name took effect (CO `effectivedate`, else `receiveddate`; CT `name_change_date`); `status_date` = the filing date (CO `receiveddate`; CT the change date); `valid_to` empty. One row per entity and day: of several changes the same day the last in filing order is kept |
| `status` `name change: old name` | for an entity's earliest listed change that prints the old name: `name` = the old name as printed, `valid_to` = the change date, `valid_from` = the formation date the state's master registry prints for the entity (CO `entityformdate`, CT `date_registration`, read for the same ids): the name before the earliest change listed is read as the name since formation. No row when no formation date is printed or it is not before the change |
| data issues | `name_change_missing_fields` (no id, new name or date), `name_change_after_read` (dated after the day read: a future effective date, not stored), `name_change_same_day` (a change replaced by a later one the same day; detail holds its names), `name_change_old_name_differs` (a later change's printed old name is not the previous change's new name, case ignored; detail holds both as printed) |

An entity's name history is its rows ordered by `valid_from`; a change is the step from one
row's name to the next. Nothing says why a name changed. The match run's registries list
(`equity.matching.resolve` `STATES`) does not read these two sources yet; the search index
has their names (`businesses`, `--show` `aka`) but not their dates.

### Forced sales from sale lists (`forced_sale`; config `surplus` or `forced_sale`)

A lien source's list can also write one `forced_sale` row per lien (`equity.adapters.liens`).
A surplus list (`surplus`) writes the sale whose surplus is held (status `held`, the row's
amount as `surplus_amount`), or paid out (`surplus_status` `paid`, `surplus_amount` 0) when the
row's amount is blank or zero and the amount the list says was paid out is above zero; its
`held_on` is the sale date the list prints, where the config names that field. A sale list (`forced_sale`: the Indiana sheriff's sale lists
of Morgan and Grant counties, and the 38 CivilView sheriff's and constable's sale pages,
`salesweb.civilview.com`, through the shared preset `forced_sale: {preset: civilview}`; every
CivilView config but Philadelphia's, whose page prints no sale date) writes the sale the list
sets, as it prints it:

| Column | Definition |
|---|---|
| `sale_uid`, `foreclosed_uid` | the list's own instrument (an `EXECUTION`), whose `principal_amount` is the judgment amount the list prints. The judgment is not copied into the sale |
| `sale_type` | the config's, from what the list says of its sales: `mortgage_judicial` where the list says each sale is under a mortgage foreclosure judgment (Morgan County IN); `other` where it says only judgment and decree of sale (Grant County IN) or only foreclosure sale (every CivilView page: a sheriff's, or Guadalupe TX constable's, sale under a court's judgment, without saying which lien it forecloses). Never read from a party's name |
| `scheduled_on` | the sale date the list prints; the latest one when its rows print several (a reset sale listed again on its new date). CivilView: the page's Sales Date column (Morris NJ prints it as 'Status Date', the field the page's search form labels 'Sales Date'); a time of day printed with it is dropped |
| `status` | the list's printed status text mapped by the config: `cancelled` where it prints CANCELLED, `postponed` for a RESET line, otherwise `scheduled` (a list of sales set to be held); `unknown` when the lien's rows map to different statuses. A sale that has dropped off the list is not marked held: the lists do not say. CivilView (`CIVILVIEW_STATUS` in `equity.adapters.liens`, the page's Status column, Louisiana's Property Status; first match wins): BANKRUPT..., HOLD, STAY..., STOPPED `unknown` (the vocabulary has no status for a bankruptcy hold or a stopped writ); PURCHASED, SOLD `held`; REDEEM... `redeemed`; CANCELLED `cancelled`; ADJOURN..., POSTPONE..., RESCHEDULE... `postponed`; a status beginning SCHEDULED `scheduled`; any other printed word `unknown`; no Status column or a blank one `scheduled` |
| `parcel_uid`, `case_uid`, `opening_bid`, `winning_bid`, `held_on`, surplus columns | only what the list prints; the Indiana lists print no parcel, case number, bid, buyer or surplus, so these are empty. CivilView: `parcel_uid` is the lot the config reads from the page (New Castle DE's parcel column; the other pages' configs read none); the sheriff's number (case number in Louisiana, civil number in Guadalupe TX) is the `instrument_number` of the sale's instrument, not a `case_uid` (no court case is linked); a purchased sale's date, bid and buyer are not written (the page's Sales Date is kept as `scheduled_on`; the sold search, which prints bids, is not read) |

### Land contracts in the lien stack (`equity.forensic.priority_stack`)

A recorded land contract (doc type `LAND_CONTRACT`: contract for deed, agreement for deed,
installment land contract, memorandum of land contract, as each source's code table maps it)
is listed in a parcel's lien stack (`--stack`, MCP `lien_stack`, the title report's
encumbrances) beside the mortgages and debts.

| Field | Definition |
|---|---|
| `kind` | `land_contract` for a `LAND_CONTRACT`; `mortgage` for a mortgage or deed of trust; `debt` for the other debt types |
| `secured_party` | the contract's vendor: the names its record gives in role `grantor`, as printed |
| `debtor_side` | the contract's vendee: the names its record gives in role `grantee`, as printed |
| amount ahead | a land contract ahead of a lien counts at the amount its record states (`principal_amount`, else `max_secured_amount`), like a mortgage at its principal; never its price (`consideration`) and never a computed balance |
| `land_contracts_ahead_amount_unstated` | land contracts ahead of the lien whose record states no amount: listed, not subtracted, and they do not make the equity unknown (`amount_ahead_unknown` keeps the other unknown items) |

The search index's lead and judgment tables (`senior_items`, `equity_behind_lien`) and the
matcher are unchanged: `config/doc_types.yaml` does not list `LAND_CONTRACT` as a lien.

### Subordinations, value sources and the petition-date rights map (`equity.forensic`)

| Field | Definition |
|---|---|
| `subordination_links` | on each stack document: the recorded subordinations pointing at it (`direction` `by`: a `SUBORDINATION` or other document whose `instrument_refs` row of `ref_type` `subordinates` names it) or that it points at (`of`), each with the other document's uid and recording date; cut to the as-of date like `renewal_links`. The document named may be the lien put behind or the new loan moved ahead: `lien_order` reads which ([lien_order](lien_order.md)) |
| `lien_order` | the open liens by recording date and in the order recorded subordinations state, or `not_settled` with the reason; each lien's recorded amount beside the later papers that change it. `rank` and the amounts ahead stay by recording date |
| `values_by_source` | each value source's latest row for the parcel (one per `source_id`, its highest tax year; with an as-of date, up to that year from the current and superseded values), with `basis` `appraised` where the source gives an appraised total, else `assessed`, and `value` as the source gives it; never averaged across sources and never adjusted by an index or a ratio |
| `equity_by_value` | beside each `values_by_source` row: the principal the open mortgages and deeds of trust of the stack state (`open_mortgage_principal_known`), how many state none (`open_mortgages_without_amount`; then the figure is an upper bound), and `value_less_open_mortgages`. Gross equity per value source, never combined |
| rights map (`--rights-map REF --as-of-petition DATE`) | the debtor's parts cut to a petition date by the as-of rule: `parcels` its name held then (a snapshot owner observed by then and not superseded under one of its records, `basis` `snapshot_owner`, or a grantee of the last deed recorded by then, `last_deed_grantee`) with each parcel's stack as of the date; `judgments` entered by then; `pending_suits` (non-bankruptcy cases filed by then with no judgment entered and no closing date by then); `lis_pendens` recorded by then, naming the name or on a parcel above, with no release recorded by then; `forced_sales` on those parcels marked `before` or `on_or_after` the date (a sale row's status is the latest list's); the entity ring's `businesses` formed by then; the timeline's `events` up to the date. Gathered by exact name in the state, so a namesake's records can appear |

### Document types added in V0051

What a recorded document is, as the recorder's index or the source names it. The type says
nothing about whether the default is real, the sale went ahead or the easement burdens a given
parcel. Each recorder code mapped to one of these is listed in its `config/recorders/` file;
codes that only might be one (a release, amendment or correction of an easement, a bare `RE`)
stay `OTHER`.

| `doc_type` | Definition |
|---|---|
| `NOTICE_OF_DEFAULT` | a recorded notice that a deed of trust, mortgage or land contract is in default: a California or Nevada notice of default (breach and election to sell), a Utah notice of default, a Texas notice of default or of cancellation of a contract for deed |
| `NOTICE_OF_SALE` | a recorded or posted notice of a trustee's or substitute trustee's sale under a power of sale (notice of trustee's sale, notice of foreclosure sale) |
| `ASSIGNMENT_OF_RENTS` | an assignment of leases and/or rents given as security for a loan |
| `EASEMENT` | a grant of an easement or right of way |

These are not in `config/doc_types.yaml` `notice_doc_types`, so they are not encumbrances in
the temporal views: a notice is rarely released of record and would read as open forever.

### Document types added in V0057

What a recorded document is, as the recorder's index names it. The type says nothing about
whether the owner has died, the lien was bonded off, the homestead claim holds, the home is
real property or the covenant binds a given parcel. Each recorder code mapped to one of these
is listed in its `config/recorders/` file; a revocation, release, amendment or correction of
one stays `OTHER`, and so does a code that only might be one (a bare `HOMESTEAD`, `BOND` or
`INDEMNITY BOND`, `DECLARATION` or `WITHDRAWAL`).

| `doc_type` | Definition |
|---|---|
| `TRANSFER_ON_DEATH_DEED` | a deed by which an owner names who takes the property on the owner's death (transfer on death deed, beneficiary deed); it conveys nothing before the death and can be revoked until then, so it is not a `DEED`. Its revocation is `OTHER` |
| `LIEN_RELEASE_BOND` | a bond recorded to release real property from a recorded lien, the lien claim then running against the bond instead of the property: a Texas bond to indemnify against a lien, a mechanic's lien surety bond, a bond to release a mechanic's lien. The bond is not itself a release: no `instrument_ref` ends the lien |
| `HOMESTEAD_DECLARATION` | an owner's recorded declaration, designation, notice or affidavit naming the property claimed as homestead (a Texas designation of homestead, a Florida notice of homestead under Fla. Stat. 222.01), including a designation of homestead combined with an affidavit that other property is not the homestead. An affidavit that only says a property is not a homestead stays `AFFIDAVIT` |
| `AFFIDAVIT_OF_AFFIXATION` | an affidavit that a manufactured home is permanently affixed to land and is to be treated as real property (an affidavit of affixation; a Kentucky affidavit of conversion to real estate). Its severance from the land is not this type |
| `RESTRICTIVE_COVENANT` | a recorded covenant, restriction or declaration of covenants, conditions and restrictions limiting or governing the use of land (deed restrictions, subdivision restrictions, a covenant of nondiscrimination). A deed that carries restrictions stays `DEED`; a condominium declaration stays `OTHER` |
| `NOTICE_TO_PRESERVE_INTEREST` | a notice recorded under a state marketable record title act to preserve an interest in land that the act would otherwise extinguish (an Ohio preservation notice, R.C. 5301.51; a Florida notice under Fla. Stat. 712.05). No loaded index prints one yet: the type is there for the recorders that will |

Federal tax lien withdrawals, certificates of release and certificates of discharge keep their
types (`RELEASE`, `PARTIAL_RELEASE`): lien status reads `RELEASE` to close a lien. A right of
way is `EASEMENT` (V0051). None of these types is in `config/doc_types.yaml`, so none is a lien
or an encumbrance in the temporal views.

### Year-dated recorded documents (`instrument_year`, `instrument_year_party`; V0059)

A recorded document whose index gives the year it was recorded but not the day, and no
instrument number: the Washington State Archives' land-records index (platform
`wa_digital_archives`). Such a document is not an `instrument`, whose `recorded_on` is a day;
a made-up day would be a guess.

| Column | Definition |
|---|---|
| `instrument_year.record_id` | the source's own id of the document (the archive's record link); the document's parties share it |
| `instrument_year.recorded_year` | the calendar year the index says the document was recorded. A year, never a date: no ordering within a year, no "after the debt date" test unless the debt's whole year is earlier or later |
| `instrument_year.doc_type` | the same vocabulary as `instrument.doc_type`, mapped from the index's type name in the county's `config/recorders/` file |
| `instrument_year_party.role` | the same roles as `instrument_party.role`, mapped from the index's party label for that document type (or the title's default); a label naming two roles at once (`Beneficiary/Trustee`, `Borrower/Beneficiary`) is `other` |

Nothing that reads `instrument` (lien status, priority, transfers, chain of title) sees these
documents.

### Chain of title from the deed indexes (`ownership_period`; search index `ownership_periods`)
Rule `chain_of_title.deed_chain` v1 (`equity.chain_of_title`). One chain per parcel and source:
the source's DEED instruments tied to the parcel (`instrument_parcel`) with a recording date.
The search index stores it as `ownership_periods` (compact); `equity.chain_of_title lake` writes
the same periods to the lake as `ownership_period` rows of the recorder's own source
(`ownership_period/deed_chain.parquet`), each with its opening deed's provenance, book and page.
| Column | Definition |
|---|---|
| order of the deeds | recording date; among deeds recorded the same day, a deed whose grantor has the chain key of a grantee of another of them comes after it; then `instrument_uid`. The index has no time of day |
| `valid_from`, `valid_to` | a deed opens a period for each grantee it names on its recording date; the next deed of the chain closes it on its own recording date (`valid_to` empty: no later deed is loaded). A deed is read as conveying the parcel: a conveyance of part of an interest is not marked in the index, so it closes the earlier holders' periods too. A deed naming no grantee opens no period |
| `owner_seq` | the grantees of the deeds recorded on one day numbered in deed order, then by name, so (source, parcel, `owner_seq`, `valid_from`) is unique |
| chain key | how the chain compares names: the printed name without the tenancy and marital tags (`equity.matching.names.TAGS`: JTWROS, JT TEN, TEN COM, H/W, ET UX, L/E, LIFE ESTATE...) then `name_key`; a name the index flags `placeholder` or `withheld` is no name |
| `deed_subtype` (lake `warranty_type`) | the kind of deed the recorder's own code table names for the deed's `doc_type_raw` (its code, or the label the config gives it: `desc`, `name`, `description`, or the code itself), the first of these the label prints: `without_warranty` (W/O, WITHOUT or NO WARRANTY), `special_warranty`, `limited_warranty`, `warranty`, `quitclaim`, `grant` (GRANT DEED), `bargain_and_sale`, `trustee` (TRUSTEE'S DEED, SUBSTITUTE TRUSTEE DEED), `sheriff`, `tax` (TAX DEED, TAX SALE DEED), `certificate_of_title`, `in_lieu_of_foreclosure`, `foreclosure`, `in_rem`, `correction`, `confirmatory`, `gift`, `donation`, `life_estate`, `partition`, `survivorship`, `bankruptcy`, `from_estate`, `condemnation`, `court_order`, `adverse_possession`, `timeshare`. Empty when the label names none of them (DEED, TRANSFER, DEED OTHER) or the source has no code table in `config/recorders/` (statewide last-sale files, ms.desoto's bare codes). `python -m equity.chain_of_title subtypes` lists every code |
| `tenancy` | the form of ownership the grantee string literally prints, the patterns of `owner_tenancy` (`equity.matching.names.TENANCY`): `entireties`, `joint_survivorship`, `in_common`, `life_estate`, `community`, `spouses` (H/W, ET UX); empty when it prints none. In the lake row, `survivorship` is true only for `joint_survivorship` and `life_estate` only for `life_estate`; nothing else is set from it |
| sole-owner window | a period whose deed names one grantee chain key and no grantee without a name (`search --parcel` `chain.sole_owner_windows`) |
| holders on a date | the periods with `valid_from` on or before it and `valid_to` after it or empty: a deed recorded that day is in force that day (`--parcel --as-of` `as_of.chain_owners`; the title report's vesting at each lien's recording date) |

Legal description parts (subdivision, lot, block) are not stored: the lake `instrument` has
only `legal_desc_raw`, and reading parts out of that text is legal-description matching, which
needs an approved rule.

## Derived facts (`derived_fact.fact`)
One row per fact, subject and run. Values are numbers, dates or yes/no.

### Transfers
| Fact | Subject | Value | Definition |
|---|---|---|---|
| `deed_days_after_suit_filed` | deed | number | days from the earliest filing date of a case naming the grantor as defendant to the deed's recording date (negative: deed came first). One row per case |
| `deed_days_after_judgment` | deed | number | days from a judgment's entry against the grantor to the deed's recording date. One row per judgment |
| `deed_consideration` | deed | number | consideration printed on the deed or transfer record; no row when none is printed |
| `grantee_shares_mailing_address` | deed | yes/no | a grantee's address equals a grantor's address (same normalized street line and ZIP) |
| `grantee_shares_surname` | deed | yes/no | a person grantee has a grantor's last name |
| `grantor_holds_grantee_registry_role` | deed | text | the registry role (member, manager, officer, organizer, agent) a grantor holds in a company grantee on the deed date; no row when none |
| `grantee_company_age_days` | deed | number | days from a company grantee's registry formation date to the deed's recording date |
| `grantor_still_mailing_address` | deed | yes/no | after the deed, the parcel's tax mailing address is still the grantor's |

### Liens, ownership and sales
| Fact | Subject | Value | Definition |
|---|---|---|---|
| `lien_age_days` | lien | number | as-of date minus the lien's recording (or entry) date |
| `lis_pendens_age_days` | lis pendens | number | as-of date minus the lis pendens' recording date (released or not; case activity is not loaded) |
| `days_past_maturity` | mortgage | number | as-of date minus the maturity date printed on the mortgage |
| `lien_recorded_during_debtor_ownership` | lien × parcel | yes/no | the lien's recording date falls inside an ownership period of a debtor on the parcel (deed history) |
| `deed_out_days_after_lien` | lien × parcel | number | days from the lien's recording to the deed conveying the parcel out of the debtor |
| `release_after_deed_out` | lien × parcel | yes/no | a release of the lien was recorded after that deed |
| `new_mortgage_after_deed_out` | lien × parcel | text | lender of the first mortgage recorded on the parcel after that deed; no row when none |
| `judgment_recorded_in_parcel_county` | judgment × parcel | yes/no | the judgment has a docketing, certified copy, abstract, certificate, transcript, renewal, revival or registration recorded in the parcel's county; written for counties whose land-record filings the judgment's source loads; elsewhere yes only where a recorded judgment names the judgment's case by case number and the case has that one judgment (`instrument_case`), otherwise unknown, no row |
| `parcel_acquired_days_after_judgment_recorded` | judgment × parcel | number | days from the judgment's recording in the county to the debtor's deed into the parcel |
| `surplus_minus_junior_liens` | sale (× instrument) | number | surplus amount minus the recorded amounts of liens junior to the foreclosed lien: liens on the sale's parcel (`lien_status`) recorded after the enforced lien and on or before the sale, not released by a release recorded on or before it (a lien whose releases are not loaded counts); only where the sale names the enforced lien, its parcel and its date, and every junior lien states an amount; related: the enforced lien |
| `junior_liens_without_surplus_claim` | sale (× instrument) | number | count of liens junior to the foreclosed lien (as above) on which no printed surplus claim rests (`surplus_claim.basis_uid`); only for sales whose list prints claims (a `surplus_claim` row from the same source) |
| `days_to_surplus_deadline` | sale | number | surplus claim deadline minus as-of date; only a deadline the source prints (`deadline_basis = document`), never one from a rule set |
| `winning_bid_minus_debt` | sale (× instrument) | number | winning bid minus the amount of the lien or judgment foreclosed (its `lien_status` amount, else the instrument's principal); related: the enforced lien |

### People and companies
| Fact | Subject | Value | Definition |
|---|---|---|---|
| `residential_parcels_owned` | entity | number | parcels with a residential land use linked to the entity at `confirmed` level (directly or through companies it holds a registry role in); residential is the publisher's code read with its code table (`config/derived_facts.yaml` `residential_land_use`, each parcel's reading in the run's `parcel_land_use.parquet`, manufactured homes flagged where the table defines them); a code the table does not define is unknown and not counted |
| `homestead_exemption_parcels` | entity | number | of those, parcels with a homestead exemption on the tax record |
| `counties_with_parcels` | entity | number | distinct counties of those parcels |
| `counties_with_judgment_recorded` | entity | number | distinct counties where a judgment against the entity is recorded (people with a judgment from a source that loads land-record filings, or with a judgment recorded through a case link, `instrument_case`) |
| `judgments_against` / `judgments_satisfied` | entity | number | judgments naming the entity as debtor; of those, satisfied, released or vacated by the docket or a recorded document |
| `judgments_assigned` / `judgments_renewed` | entity | number | of those judgments, the ones a record says were assigned to a new holder, or renewed or revived; zero means none is loaded |
| `days_since_last_satisfaction` | entity | number | as-of date minus the latest satisfaction date |
| `co_owner_on_same_judgment` | parcel × judgment | yes/no | every owner of the parcel is a debtor on the judgment |
| `lender_related_to_debtor` | instrument × party | text | how a lender of a mortgage on the debtor's parcel is tied to the debtor: `debtor_name` (the debtor itself), `debtor_address` (the lender's address of record is the debtor's, street and ZIP) or `debtor_company` (a company the debtor is linked to at confirmed level) |
| `lender_registry_status` | instrument × business | text | the registry status (as printed: active, inactive, dissolved, ...) of the one registry entity a mortgage lender's name names |
| `mortgage_later_instrument` | instrument × instrument | text | the ref type of a document recorded against a mortgage that does not close it: `partial_release`, `assigns`, `modifies`, `extends`, `subordinates`, `corrects`, `re_records`, `substitutes_trustee` |
| `same_lender_mortgage_days_from_release` | instrument × instrument | number | for a released mortgage: the later mortgage on one of its lots from a lender with the same name key, the one nearest the release; its recording date minus the release's (negative when recorded first) |
| `company_formed_after_debt` | debt × business | number | days from a debt to the formation of a registry entity run (member, manager, officer, director) by the person debtor (auto rule) or by a person who runs the debtor's own company at the same address; rule suffix `debtor_officer` / `shared_officer` |
| `debtor_address_at_company_parcel` | party × parcel | yes | the debtor's own address is the situs address of a parcel one of the debtor's companies (auto rule) owns |
| `homestead_exemption_on_parcel` | parcel | yes/no | the latest assessment year with a homestead value says homestead, for a parcel linked to a person at confirmed level |
| `owner_mailing_address_is_situs` | parcel | yes/no | a roll owner listed for the parcel has the parcel's own situs street line and ZIP as mailing address (no when none of its owners with a mailing address does), for a parcel linked to a person at confirmed level; it says where the tax bill goes, not who lives there |
| `parcel_census_tract` | parcel | text | the 2020 census tract (11-digit GEOID) the U.S. Census Bureau geocoder places the parcel's situs address in (`equity.geocode`, vintage Current_Current), for a parcel linked to a person at confirmed level; only when the parcel has one situs address, the geocoder matched it, and the matched county is the parcel's own county; cites the parcel and the address |
| `nearest_power_plant_km` | parcel → facility | number | great-circle kilometres (mean Earth radius 6371.0088 km) from that geocoded point to the nearest EIA-860 power plant (`facility`, `power_plant`) within 100 km, rounded to metres; no row when none is that close; ties go to the lower facility_uid |
| `parcel_tract_in_qoz_2027` | parcel | yes/no | yes when the parcel's `parcel_census_tract` GEOID is on the U.S. Treasury list of Qualified Opportunity Zones designated for 2027 (`area_fact` `qoz_designated`, vintage `qoz_2027`; 2020 tracts, effective 2027-01-01 per Treasury); no when it is not; no rows at all when the lake holds no copy of the list. It says the tract is listed, not that any investment qualifies |
| `grantee_resold_days_after` | instrument × instrument | number | for a deed a debtor granted: days to the first later deed of the same parcel in which one of its grantees is a grantor |
| `company_control_people` | business | number | distinct people (name key of two or more words) a registry lists as member, manager, officer or director of a debtor's company (auto rule); 1 is a single-person company as far as the registry shows |
| `obligor_class` | party | text | `public`, `religious` or `nonprofit`: the first class in `config/derived_facts.yaml` `obligor_class` whose pattern is in a non-person debtor's name |
| `owner_tenancy` | parcel | text | the form of ownership the owner string states (entireties, joint_survivorship, in_common, life_estate, community, spouses), as written; no row when it states none |
| `owner_sources_disagree` | parcel | yes/no | two owner sources give different owner names for the same date |
| `name_frequency_in_state` | party | number | distinct parties in the state's loaded sources with the same normalized name |
| `holder_registry_status` | instrument or judgment | text | the registry status (active, inactive, dissolved, revoked) of the one registry entity the claim's creditor of record names; assignees are not loaded, so the holder is the creditor the record names |
| `index_document_mismatch` | instrument | text | the fields (date, book/page, amount, parties) where the index and the document image disagree |
| `instrument_unmatched` | instrument | yes/no | a recorded instrument tied to no parcel after every matching rule |
| `debtor_named_as_creditor` | party × instrument | text | a record in the run names a party with the debtor's name (organization by normalized name, person by a name key of two or more words) as the one owed: `creditor_of_record` (a claim's creditor, or a court judgment's creditor or plaintiff), `secured_party` (a UCC financing statement the run does not count as a debt) or `lender` (a mortgage); name only, a lead to read against the record (V0043). A name with more than 100,000 debtor-and-record pairs in the run (a national bank) has one row per debtor instead: `value_num` = how many records name it, no related record |
| `debtor_borrower_not_owner` | instrument × party | text | a mortgage whose borrower has the debtor's name, on parcels (value) that no owner of record with the debtor's name holds and the debtor is not matched to; name only (V0043) |
| `lender_took_title_days_after` | instrument × instrument | number | days from a mortgage on the debtor's parcel to a deed into a party with the lender's name on the same parcel (V0043) |
| `deed_between_judgment_filings` | instrument × judgment | number | days from a judgment's recording in a county to a deed the debtor granted there before the judgment's next recording; no lapse period applied (V0044). Mortgages in the same gap are listed at index level, not as a fact: the stack's `mortgages_between_recordings` (`equity.forensic`, `docs/search.md` "Forensic tracing") |
| `lien_recorded_days_before_petition` | instrument × case | number | a bankruptcy petition's filing date (name match, review) minus the debt's date; negative when the debt came later (V0044) |
| `deed_days_before_petition` | instrument × case | number | a bankruptcy petition's filing date (name match, review) minus the recording date of a deed the debtor granted (V0044) |
| `mers_named` | instrument | text | roles in which MERS (MORTGAGE ELECTRONIC REGISTRATION ...) is named on a mortgage or an assignment citing it (V0045) |
| `assignment_names_assignee` | instrument × instrument | yes/no | whether an assignment citing the mortgage names a party as assignee (V0045) |
| `release_party_in_assignment_chain` | instrument × instrument | yes/no | whether the matched release's lender name is the mortgage's lender or an assignee in its assignment chain; mortgages with assignments only (V0045) |
| `lis_pendens_names_prior_holder` | instrument × instrument | number | days from an earlier lien or mortgage on the same parcel to a lis pendens naming its creditor, lender or assignee (other than the debtor it was matched through); rule_id ends with the earlier instrument's doc type (V0046) |
| `release_matches_no_lien` | instrument (× instrument) | yes/no | a recorded RELEASE that no lien_status row and no debt names as its matched release; related: the instrument it cites, if any; rule_id ends with cites_none, cites_loaded or cites_unloaded (V0047) |
| `mortgage_same_day_as_deed_to_borrower` | instrument × instrument | yes/no | a recorded mortgage and a DEED recorded the same day on one of its lots to a grantee with a borrower's name (the printed pattern of a purchase-money loan; no legal finding) (V0052) |

### Chain of title (search index `chain_facts`, lake `derived_fact`; V0058)
Rule `chain_of_title.<fact>` v1, in `derived_fact`'s columns (subject, related, value, as_of,
citations as `source_id:instrument_uid`). Stored in the search index (`chain_facts`) and, by
`python -m equity.chain_of_title lake`, in the lake as `derived_fact` rows
(`data/lake/<source>/derived_fact/deed_chain.parquet`, one file per deed source; V0058 adds the
five names). In the lake, run_id is `chain_of_title@1:<as_of>:<first 12 hex of sha256(source_id)>`
with as_of the source's latest, and row_id the first 32 hex of sha256 of run, rule, fact,
subject, related record and text value (as the match run's). The lake holds no parcel roll per
deed source, so `parcel_no_deed_loaded` is in the search index only.
as_of is the latest recording date in the deed's chain (for `parcel_no_deed_loaded`, in the
parcel's county). A chain key compares whole names: a grantor printed `TESTOWNER ALPHA` and a
previous grantee printed `TESTOWNER ALPHA AND BETA` as one party have different keys, so
`deed_grantor_not_prior_grantee` is yes for them.
| Fact | Subject | Value | Definition |
|---|---|---|---|
| `deed_grantor_not_prior_grantee` | deed × previous deed of the chain | yes/no | yes when no grantor of the deed has the chain key of a grantee of the previous deed, no when one has; no row when either deed names nobody |
| `grantor_prior_conveyance_days` | deed × earlier deed | number | days from the latest earlier deed of the chain granted by one of this deed's grantors (same chain key) to this deed, when no deed from that earlier one up to this one names that grantor as a grantee; no row otherwise. A correction or re-recorded deed gives a row too (its subtype says which) |
| `deed_co_owners_changed` | deed × previous deed | text | `added`, `removed` or `added_and_removed`: the two deeds' grantee chain keys share at least one name and are not the same; no row when they are the same, share none, or either names nobody |
| `chain_owner_unknown` | deed × parcel | yes | the deed names no grantee with a name, so the chain names no holder from it to the next deed |
| `parcel_no_deed_loaded` | parcel | yes | the parcel (any source's record) has no dated DEED in the index, and its county (five-digit prefix) has at least one; cites the parcel's records, there being no deed to cite |

### Recorded judgment ↔ court case (`instrument_case`; V0042)

| Column | Definition |
|---|---|
| `instrument_case.*` | derived (rule `case_link.exact_case_number` v3, `equity.case_links`): a recorded document of the recorder read by the rule (an instrument whose `doc_type_raw` `config/judgment_filings.yaml` lists for its recorder: a recorded judgment, or a judgment's renewal, revival or assignment; or one of doc_type `LIS_PENDENS` (v2), `RELEASE`, `PARTIAL_RELEASE`, `ASSIGNMENT`, `EXTENSION` (v3)) whose index text (`legal_desc_raw`, upper-cased, spaces collapsed), or one of its ` \| `-separated lines (v3), matches the recorder's `pattern` in `config/case_links.yaml` whole, giving a case number in the court's form (`case_number_norm`), linked to each current `court_case` of a listed court of the county with exactly that `case_number_norm` and `filed_on` on or before `recorded_on` (or unknown). Where the recorder's spec has a `court_suffix` (v3; Hernando: the court's trailing division code `AXMX`, which the index never prints) that trailing code is removed from the court's `case_number_norm` before comparing, and `case_number_norm` here is the number without it. `case_number_text` is the index text read. Both rows are cited (`instrument_row_id`, `case_row_id`); no name, amount or party is compared. A recorded document with no link is not evidence that it has no case. `python -m equity.case_links numbers` lists every number read, linked or not |
| `judgment_lien_filing.judgment_class` (V0064, `equity.judgment_filings` v3) | what a recorded judgment's own index entry prints it to be, by the first matching rule of `config/judgment_classes.yaml`; the case number printed on the entry comes first, then the words. `state_money_judgment`: a state civil case number. `federal_money_judgment`: a federal civil (`CV`) case number. `judgment_lien`: the entry is titled a judgment lien and prints no more exact case number. `tax_lien`: it prints a tax lien or tax judgment. `other_lien`: it prints a notice of lien, or a statutory, city, municipal or mechanic's lien. `criminal_case_judgment`: a misdemeanor or felony case number (fines, costs, restitution owed to the State or a county). `unclear`: the entry does not say; the creditor's name is never used to guess. NULL: no rule set covers the recorder. Entries of family-court cases and releases filed among the judgments get no filing row. Covered: West Virginia county clerks |
| `judgment_lien_filing` (land records, `equity.judgment_filings` v3) | a recorded judgment (a recording kind: `docketed`, `certified_copy`, `abstract`, `certificate`, `transcript`, `foreign_registration`) is a filing of itself (`judgment_uid` = `instrument_uid`). A renewal, revival or assignment of a judgment (v2: a code the recorder's published doc-type list names as one of a judgment) is a filing of the judgment it cites only: the recorded judgment its own `instrument_ref` names (`extends` for renewal and revival, `assigns` for assignment), `judgment_uid` = that cited record and `instrument_uid` = the renewal or assignment; one that cites nothing gives no row. Assignments of a judgment are read where the recorder loads them with an `assigns` ref: NY Erie (10A, 103), the Tyler Self-Service counties (Delta, Ector, Kaufman, Lamar, Mills, Navarro, Randall, Winkler TX; Yuma AZ; Ada ID; Orleans NY; Garfield WA) and the Helion Oregon counties (Harney, Klamath, Lincoln, Polk, Wasco, Yamhill); where the county's own recorded judgments are not listed (AZ, ID, Orleans NY, OR, WA) the cited record gets the assignment filing only, and no lien is claimed for it. Partial assignments are not listed |

### Court record beside land record (`rule_output`, `equity.court_land`; V0007 table)
Rows of the generic `rule_output` table (`subject_kind` judgment, `subject_id` the court
judgment_uid, `result` JSON, `citations` JSON list of `table:id` refs), written to
`data/lake/<court source>/rule_output/court_land.parquet`. `run_id` is
`<rule_id>@<version>:<computed on>`. Which recorded documents are a court judgment's:
its **recorded judgments** are the judgment row's `lien_instrument_uid`, its land-records
`judgment_lien_filing` rows of a recording kind (with an `instrument_uid`) and, when it is the
only judgment of its case, the recorded judgments whose printed case number links them to the
case (`instrument_case`); a **recorded satisfaction** is a dated recorded document that
releases, satisfies or vacates one of those (`equity.matching.claim_events`, basis recorded:
`instrument_ref` releases, an index-text citation, a land satisfaction / release / vacated
filing), a land satisfaction or release filing of the judgment itself, or (only judgment of the
case) a `RELEASE` linked to the case by case number; a **recorded renewal** is a land renewal or
revival filing of the judgment or of one of its recorded judgments, or (only judgment of the
case) an `EXTENSION` linked to the case by case number. A **court satisfaction** is a dated
`judgment_event` `satisfied` or court `judgment_lien_filing` `satisfaction`; a **court
renewal** a dated `judgment_event` `renewed` / `revived`, `clock_event` `renewal_granted` /
`revived`, or court `judgment_lien_filing` `renewal` / `revival`.

| Rule | Subject | Result | Definition |
|---|---|---|---|
| `court_land.satisfaction_dates` v1 | judgment | dates, counts, uids | written when the judgment has a recorded satisfaction, or has a court satisfaction and at least one recorded judgment. `court_satisfied_on` and `land_satisfied_on`: the earliest of each side, empty when that side has none loaded; `land_minus_court_days` when both; `court_satisfactions`, `land_satisfactions` (counts), `land_instrument_uids`, `recorded_judgment_uids`; `court_source_satisfied_events`: how many `satisfied` events the judgment's court source holds in all (0: that source loads no satisfactions, so an empty court date says nothing about the court). No word says which side is right or whether the gap matters: a saved search compares the dates |
| `court_land.renewal_pair` v1 | judgment | dates | one row per court renewal and recorded renewal of the same judgment: `court_event`, `court_on`, `land_instrument_uid`, `land_on`, `land_minus_court_days`, `land_link` (`judgment_lien_filing` or `instrument_case`: how the document is the judgment's) |
| `court_land.renewal_dates` v1 | judgment | dates, counts, uids | each side's renewals of one judgment, whether or not the other side has any (`renewal_pair` holds only pairs). Written when the judgment has a recorded renewal, or has a court renewal and at least one recorded judgment. `court_renewal_dates` and `land_renewal_dates`: distinct dates, ascending, empty when that side has none loaded; `court_renewals`, `land_renewals` (counts); `court_events` (event or filing kinds); `land_instrument_uids`; `land_links` (`judgment_lien_filing` or `instrument_case`); `recorded_judgment_uids`; `court_source_renewal_events`: how many court renewals the judgment's court source holds in all, of any judgment (0: that source loads no renewals, so an empty court side says nothing about the court). A saved search compares the sides |

### Tax list row ↔ recorded instrument (`rule_output`, `equity.tax_list_links`; V0007 table)
Rule `tax_list_link.name_amount_date` v1 (`config/tax_list_links.yaml`), written to
`data/lake/<list source>/rule_output/tax_list_links.parquet`, `subject_kind` instrument,
`subject_id` the list row's instrument_uid, citations both instruments and both debtor parties.
A list row (a current instrument of a listed tax-warrant or top-delinquent list with a
five-digit county, an amount above zero and a date) links to a current recorded instrument of
one of the list's recorder sources, of a listed doc_type, in the same county, when a debtor of
each has the same name key (upper-cased, punctuation as spaces, the filler words and suffixes of
`equity.tax_list_links.STOP` removed, repeats dropped, words sorted; two or more words), the
same generational suffixes (none on both counts as the same), `principal_amount` equal to the
cent, and the list's date rule: `same_day` (recording date = the list's filing date) or
`on_or_before` (recording date on or before a list that prints only an as-of date). `result`:
`recorder_instrument_uid`, `recorder_source_id`, `county_fips`, `name_key`, `amount`,
`list_date`, `recorded_on`, `date_rule`, `candidates` (how many recorded instruments link to
the list row: more than one is stated, never resolved). No fuzzy or partial name is compared;
a list row with no link may be recorded under another name or amount, or where no index with
amounts is loaded.

### Recorded mortgage ↔ parcel by its printed lot (`instrument_parcel`, `equity.lot_links`)
Rule `lot_link.one_property` v1, for the counties `config/parcel_lots.yaml` marks `tie`, written to
`data/lake/<recorder source>/instrument_parcel/lot_links.parquet` with `method` `legal_desc_rule`: a
current MORTGAGE or DEED_OF_TRUST with no parcel of its own, whose legal description is read in full
(`equity.legal_lots`; subdivision names learned from deeds tied by book and page) and can mean
exactly one parcel of the county's roll. Every part prints a known subdivision and a lot, four lots
at most, and the parcel's own number holds one of them and the block when one is printed.
`evidence` holds `label` (`linked by rule`: worked out, never printed on the record), the rule, and
the subdivisions, blocks and lots read. How often it is right: `docs/mortgage_search.md`.

### Recorded deed ↔ parcel by book and page (`instrument_parcel`, `equity.deed_links`)
Rule `deed_link.book_page` v1 (`config/deed_links.yaml`), written to
`data/lake/<recorder source>/instrument_parcel/deed_links.parquet` with `method`
`book_page_xref`. A current instrument of a listed recorder source and doc_type links to a
parcel when the parcel roll's current `owner_snapshot` row prints the same deed book and page
(leading zeros ignored) in the same county, no other document of that source and county has
that book and page, and the instrument was recorded on or before the day the roll was read.
Provenance is the instrument's; `evidence` holds `rule`, `book`, `page`, `parcel_source_id`,
`parcel_source_record_id` and `parcel_observed_on`. The roll prints one deed per parcel, its
latest, so an earlier deed (or a mortgage, lien or release) has no such link: that says nothing
about the parcel it concerns. Rewritten by each run; run it again after each recorder build. A
recorder with `named: true` (Westchester NY, whose list prints wrong numbers) links a deed only to a
parcel whose listed owner shares a word with one of its parties (three letters or more, or two with a
digit; not LLC, TRUST and the like); `evidence` then holds `names_checked`.

Rule `deed_link.deed_number` v1 is the same comparison for a clerk who numbers documents in a
series per kind and prints no book and page: Dutchess NY's deed `2022-1234` is book `22022`,
page `1234` on the state's assessment roll. The recorder's `number` and `roll_book` patterns
say which parts are compared, and only documents of the listed doc_types are looked at (a
mortgage may carry the same number).

Rule `deed_link.sale_book_page` v1 is the same comparison against a sales file, which prints the
book and page of every sale it holds, not only each parcel's latest deed (Florida's
`fl.dor.sdf`: sales of 2025 and 2026). The deed must be the only document at the sale's book and
page and be recorded in the sale's month or the three after it; the file prints no day. It takes
every parcel of the sale. `evidence` holds `sales_source_id`, `sale_source_record_id` and
`sale_month` in place of the roll's three. A deed and parcel the roll ties keep the roll's row.

### Recorded mortgage ↔ parcel, linked by rule (`instrument_parcel`, `equity.mortgage_links`)
Written to `data/lake/<recorder source>/instrument_parcel/mortgage_links.parquet` for the sources
of `config/mortgage_links.yaml`. These parcels are worked out, never printed on the record:
`evidence.label` is always `linked by rule`, with the rule and both documents' references, and
they are shown that way. Provenance is the linked document's own. How they were tested and how
far they reach: `docs/mortgage_links.md`.

| Rule and `method` (V0066) | A document is linked when |
|---|---|
| `mortgage_link.same_day_deed` v1, `same_day_deed` | a current MORTGAGE or DEED_OF_TRUST with no parcel of its own; exactly one current DEED of the same source and county, recorded the same day, names as grantee the exact name key of one of its borrowers (two or more words, not also its lender), counting deeds tied to a parcel or not; that deed is tied to exactly one parcel; and the two legal descriptions, where both print a number, have one in common (`legal_descriptions`: `same words`, `share a number` or `not compared`) |
| `mortgage_link.cited_mortgage` v1, `cited_document` | a current assignment, payoff, partial release, modification, extension, subordination or trustee substitution with no parcel of its own that cites a mortgage (`instrument_ref`) recorded on or before it: it takes that mortgage's parcels (`mortgage_parcel` says whether those are printed in the index or linked by rule). A partial release takes one only when the mortgage has a single parcel |

### Recorded mortgage ↔ parcel by borrower and town (`instrument_parcel`, `equity.town_loans`): not approved
For a clerk whose index prints no lot, block or address for a loan, only a town (`config/town_loans.yaml`:
Westchester NY) or nothing (Erie NY, `towns: whole county`: the county stands for the town below). `run`
refuses a clerk until the owner fills in its `approved`; `report` and `check` only count.
Rule `town_loan.same_owner_town` v1, `method` `same_owner_town` (not in V0066's list yet): a current
MORTGAGE or DEED_OF_TRUST with no parcel of its own that prints exactly one town the settings name
takes the one parcel in that town that fits a borrower (not also its lender, not a public agency of the
settings). Names are the same by the same words in any order (people two or more; companies without the
legal form, unless both print one and they differ). Names are alike, which only ever stops a link, when
all words of two letters or more of one (two or more words) stand in the other, apostrophes dropped and
particles (DE, MC) also read with the next word; companies by the same words or letters without legal
form, short forms made one. A parcel fits when a deed to the borrower recorded on or before the loan is
tied to it, or when the current owner list names the borrower on it and the parcel's own tied deed does
not say otherwise: one recorded after the loan and not from a borrower takes it out; one on or before
it, from a borrower to somebody else, leaves it counted but unable to take the loan. It must be the only
parcel that fits any borrower or a name like theirs. No link while a deed in that town (or that prints
no known town) by a borrower or a name like theirs leaves it open: a deed to them on or before the loan
tied to no parcel there; such a deed after the loan, when only the list names them; any deed to them
within 30 days after the loan; a deed from them to somebody else on or after the loan's day or, tied to
no parcel there, after the day the owner list runs to (the end of the last month in which the list names
the buyers of its tied deeds at least nine tenths as often as in the middle month); when only a deed
names them, such a deed tied to no parcel since they bought; a deed recorded the loan's day, not from
them and not tied to this parcel, to a name that is a borrower's but for one letter of one word
(initials aside), or numbered just before the loan and within three letters of a borrower's whole name;
or, when only the list names them, a printed deed that is tied to none and stands in a book that, by the
clerk's own papers, begins after the loan. `evidence` holds `label` (`linked by rule`), `rule`, the
loan's own reference, the town, `borrower_named_by` (`deed`, `list` or both), `deed_to_borrower` (empty
when only the list names them) and `owner_list_to`. No link says nothing about a loan. Measured: `docs/pilots/ny.md`.

A mortgage without a link says nothing about any parcel: a refinance has no deed beside it. An
index that prints no loan amount still shows that a mortgage exists, amount unknown.

### Recorded document ↔ parcel as the county prints it (`instrument_parcel`, `instrument_ref`, `equity.county_guides`)
One guide per recorder index (`config/county_guides/<source_id>.yaml`, format and accuracy in
`docs/county_guides.md`) says how that county prints a parcel. Rules `county_guide.<rule>` v1,
written to `data/lake/<recorder source>/instrument_parcel/county_guides.parquet` by
`uv run python -m equity.county_guides run`, link a current instrument to a parcel in two ways:

- `method` `index_parcel_id`: a key read from the document by the guide's pattern (the printed
  parcel number, or a street address, with the town or postcode where the guide's key has it) equals
  the same key read from the parcel roll. A key that two parcels of the county share links nothing,
  nor does a street address whose two sides print different directions (12 N Main St, 12 S Main St).
- `method` `assessor_deed_ref`: a second stored source of the same county (an assessor's sales
  list) holds this very paper, by its number or its book and page, with its parcel. The document
  must be the only one of the index with that number or place, and the second source must date the
  paper within 366 days of the index (book numbers start again).

Only current rolls and sales lists are read. A document takes the parcels of the first rule of its
guide that gives it any; a stored link of the same document and parcel is not repeated. `evidence`
holds `rule` (`county_guide.<rule>@1`), `key` (what both sides hold), `parcel_source_id` and
`part_of_parcel` (the document says it covers a part of the parcel). A link by anything but a
printed parcel number (a street address, a deed's page, a sales list) also holds `label` `linked by
rule`: the parcel was worked out, not printed on the record.

The rows of a rule are written for a document type only when the guide's `measured` block calls it
`links`: on held-out files, over 150 or more documents that something other than the rule can check,
at least 98 in 100 of its parcels were right after what chance alone would give is taken off, and no
check of that size was under 95 and none of 20 or more under 90. The documents that no earlier rule
ties, the ones a rule adds, are also checked by themselves, and must not fall under the same two
limits. A document that the rule ties to several parcels is right when none of them is another owner's:
a rule that reads a lot writes such documents only when 95 in 100 of 20 or more were right, any other
rule unless they fall under those limits. A county's own printed number that passes on one type is read
the same on its others, unless
they have a check of their own: 150 or more documents, or 20 or more under 95. The figures carry the
number of the rules they were measured with, and a guide whose rules changed since writes nothing. A
county with a stored file missing on the machine is not run. A rule that reads a lot out
of legal text (`same_lot`, `lot_in_number`, and a `number` rule marked `reads_lot`, as every one that reads
`parcel.legal_desc_raw`, the land as the assessment roll prints it (V0067), must be; its key holds a
printed lot or block) is legal-description matching, which needs an approved rule: it is measured,
and written (`method` `legal_desc_rule`) only while `config/lot_rule.yaml` holds the day the owner
approved it. It holds none yet. (Hernando FL's `legal_desc_rule` rows are another rule's,
`equity.lot_links`, above: `evidence.rule` tells them apart.)

`method` `notation` rows of `instrument_ref` (`.../instrument_ref/county_guides.parquet`) link a
release, assignment or modification to the one earlier document of the same index whose number, or
book and page, it prints, when the guide's citation rule passed the same test (the same person on
both papers, or the same amount). A partial release has a row only with its own single whole parcel,
by a stored link or a rule that passed, which is its `scope_parcel_uid`. A pair the source already
holds is not repeated. No row, because a loan wrongly read as paid looks like equity, for: a release
that names less land than the loan (the loan has a parcel, or prints a number, or text about its land
that the guide cannot read, that the release does not, or the release speaks of a part of a parcel;
one that names no land at all is a release of the loan, and has a row); a partial release of a parcel that is not one of
the loan's; two papers that both have parcels and none in common; and, for a type whose check by the
owners' names passed, two papers whose owner sides have names and none in common.

Provenance is the instrument's. No link says nothing about the parcel: the county may print none, or
one that is not on the roll. Rewritten by each run; run it again after each recorder or roll build.

### ACRIS citation by CRFN or reel and page (`instrument_ref`, `equity.ref_links`)
Rule `ref_link.acris_citation` v1, written to
`data/lake/<ACRIS source>/instrument_ref/ref_links.parquet` with `method` `index_xref` (the
citation is ACRIS's own cross-reference; only the key it cites by is looked up). A citation is
one CRFN or one reel citation (year, borough, reel, page, all above zero) of a current
`unresolved_reference` data_issue of `ny.nyc.acris.real` or `ny.nyc.acris.personal`. It links
the citing document to the one current instrument of the same source whose `instrument_number`
is that CRFN, or whose `book_type` is REEL with that reel as `book` and that page as `page`
(leading zeros ignored), recorded in the borough's county in the reel's year. Exactly one
document must carry the key, it must be another document, and it must be recorded on or before
the citing one; otherwise no row. A release (`releases`) must also be recorded on every parcel
the cited document is recorded on: one on some of a blanket mortgage's lots frees those lots, not
the mortgage, and one on none of them cannot be told from an error, so neither has a row (a cited
document with no parcel is not checked). `ref_type` is the citing document's. A partial release takes
the citing document's one parcel as `scope_parcel_uid`, and with several parcels has no row. A
pair the source's own `instrument_ref` rows already hold is not repeated. Provenance is the
data_issue's (the citing document's source record). Rewritten by each run; run it again after
each ACRIS build. On the lake of 2026-12-27 it wrote 5,498,087 rows for `ny.nyc.acris.real`
(540,296 citations name no loaded document, 168,009 releases miss a lot of the cited document,
63,942 partial releases cover several parcels).

### Federal judgment registrations (source `us.courtlistener.judgment_registrations`)

| Column | Definition |
|---|---|
| registration | a district-court docket in CourtListener's docket bulk file whose `cause` (the cause the clerk entered in CM/ECF) matches `cause_pattern` in `config/courts_federal/us.courtlistener.judgment_registrations.yaml` ("28:1963 Registration of judgment from another district", "Registration of Foreign Judgment", "M 18-302 Registration of Foreign Judgment"), or whose court and case type the config lists (none yet). The case name, case type and nature of suit are not read for this: a docket with no such cause is not one, whatever its caption says |
| `court_case.case_type` = `judgment_registration` | the registration docket: `case_uid` `courtlistener:<docket id>`, `court_id` `us.<court>`, `case_number_norm` `<office>:<docket core>`, filed and terminated as the docket gives them; the caption split once at the first " v. " into a `plaintiff` and a `defendant` party (the original case's parties as captioned) |
| `judgment_lien_filing` kind `foreign_registration` | venue `court`, `filed_on` the docket's filing date, `index_reference` the docket number, `county_fips` from `court_counties` (only a district that is one county-equivalent, `dcd` 11001: the docket names no county, so a registration elsewhere has no filing row). `judgment_uid` the linked FJC judgment's, else `courtlistener:<docket id>:registered` (unlinked; no `judgment` row is written for it) |
| link (rule `registrations.caption_cites_case` v1) | the case name and full case name together name exactly one district court other than the registering one (long name "Southern District of Florida", CourtListener's short name "S.D. Florida" or citation "S.D. Fla.") and exactly one civil case number ("[office:]yy-cv-number", "yy Civ. n"); the FJC IDB money judgments in the lake on that court with `case_number_norm` `<office>:<yy><number padded to 5>` (any office when none is given) are the candidates, and exactly one links. Read when the snapshot is extracted. No name, amount or date is compared; an unlinked registration is not evidence that no judgment exists |
| `clock_event.event` = `registered_other_district` | a linked registration, on the FJC judgment: `event_date` the registration's filing date, `related_case_uid` the registration's `case_uid`, `note` the rule. Whether registration extends or creates a lien is the state rule's question, not stored |

### Parcel facts (search index `parcel_facts`)
Stored by `compact` for every parcel in the index (view `v_parcel_facts`), shown by `--parcel`
as `parcel_facts`. Each is recomputed from the index's own rows; none is a label: "absentee
owner" or "long tenure" are saved searches over them.
| Fact | Value | Definition |
|---|---|---|
| `owner_mailing_is_situs` | yes/no | yes when an owner of record (any source) has an address with the same street key and ZIP as one of the parcel's situs addresses; no when owner addresses and a situs are known and none is the same; empty when either is missing |
| `owner_mailing_in_state` | yes/no | yes when an owner's address is in the state of the parcel's source; no when owner addresses with a state are known and none is; empty otherwise |
| `deeds_loaded` | number | DEED documents tied to the parcel in the index: the sources loaded, not every deed ever recorded (a "last sale" file gives one) |
| `last_deed_on` | date | the latest recording date of those deeds; how long the owner has held the parcel is the as-of date minus this, worked out by the search that asks |

### Parcel context (search `--parcel` `context`; `equity.parcel_context`, rule version 1)
What loaded listings and parcel points say around one parcel. Context only: never a ranking
input, and no label ("rental", "active", "busy", "risky"). Computed when `--parcel` asks, from
the index's rows; nothing is written to the lake (no migration). Which sources are which kind
of listing is a written list, `config/parcel_context.yaml` (`listing_kinds`); a source not
listed gives no context rows.

| Kind | Definition |
|---|---|
| `rental_registry` | a city's register of long-term rental properties: the registration, licence or certificate it requires before a dwelling is let (Boulder rental licences, Detroit rental registrations, Syracuse rental registry) |
| `short_term_rental` | a city's licence, permit or registration for short-term (transient) rental of a dwelling |
| `building_permit` | a permit or permit application for work on a property (building, construction, trade, electrical, demolition, board-up, landmark, development) as the city, county or appraisal district publishes it |

| Fact | Value | Definition |
|---|---|---|
| listing on a parcel (`basis`) | `parcel_link` / `situs_address` | `parcel_link`: the listing's source ties it to the parcel by the source's own parcel id (`instrument_parcels`). `situs_address`: the source names no parcel, and the listing's `CITED PROPERTY` party (the property address as printed) has the same `street_key` and ZIP as one of the parcel's situs addresses (index table `listing_sites`, stored by `compact` and `pull`). A listing tied both ways counts once, as `parcel_link` |
| `listings` | number | the listings of the kind on the parcel |
| `sources_searched` | list | the listed sources of the kind that are in the index and whose config `county_fips` is the parcel's county (the first five characters of `parcel_uid`). A kind is absent when no source of it is searched and none is found: absent is "not covered", not "not listed" |
| `sources_found` | list | the sources the listings come from (a source with no county in its config, or a parcel link in another county, can be found without being searched) |
| `instrument_number` | text | the registration, licence or permit number the listing prints (the lake `instrument.instrument_number`: the config's `uid` field(s); index supplement `listing_numbers`, kept for listed sources only) |
| `dated_on`, `date_field`, `fetch_day` | date, text, yes/no | the listing's date as the source prints it in the config's `date_field` (issue, filing, entry, expiration date: the column name is given, its meaning is the source's). `fetch_day` is yes when the source prints no date and the list is dated the day it was fetched (`date_field` = `listed_on`) |
| `first_dated_on`, `last_dated_on`, `by_year` | date, date, counts | the earliest and latest `dated_on` of the kind's listings, and the number of listings per calendar year of `dated_on` |
| `job_value_total`, `job_value_listings` | number, number | the sum of the listings' printed job value (`instrument.consideration`: the column the config maps as `consideration`, the source's valuation, estimated or revised project cost or job value, as printed, not adjusted), and how many listings print one. Listings printing none are not counted; empty when none prints one |
| `parties[].owner_name_key` | yes/no | yes when the listing party's name key (two or more words, no name flag) equals the name key of an owner of record of the same parcel (any source): a same-name lead, never identity |
| `owner_name_key_listings` | number | listings of the kind with at least one such party |
| `rows`, `rows_left_out` | list, number | the listings newest first (by `dated_on`, then ref), at most `max_listed` (setting, 50); the counts and sums cover all of them |
| `facts` | as printed | the listing's `instrument_fact` rows (permit status, work class, square feet, units), as the source gives them |

`--show` lists `listings_same_name`: listings of any listed source, on any parcel, naming a
party with the record's name key (two or more words, no name flag), each with its parcels;
`basis` `same_name_key`. A lead to read, never a match.

Rental registration name lists (`rental_name_lists` in the same config: the
`config/person_lists` rental lists, which carry owner names and mailing addresses but no
parcel in the index): a lead's fact sheet gives, per parcel, `rental_name_list_matches`, the
names in those lists of the lead's state with the lead's name key (two or more words, no name
flag), each with `same_address` (the list's address_id is the parcel's situs or an owner's
mailing address) and `match` `same_name_key` or `same_name_key_and_address`. An objective
name (and address) match, never identity and never a parcel: the lists do not say which
parcel is let. The fact sheet (version 6) also carries each parcel's listings by kind (the
counts and dates above, no rows), its `parcel_facts`, and the deed chain's open holders with
the tenancy the deed prints (`chain_open_holders`).

The lead export (`uv run python -m equity.lead_export export --run <STATE> --index
data/search_index.duckdb`) adds the same parcel context to each claim's auto-matched parcels,
read from the search index (`equity.facts.parcel_context_facts`); without `--index` the CSV
is unchanged. Its columns (`CONTEXT_COLUMNS` in `equity.lead_export`): `parcel_listings` (per
parcel and kind, the listings, how many name an owner's name key, first and last date),
`parcel_chain_open_holders` (each open holder as printed, ref, date and printed tenancy),
`rental_name_list_matches` and `rental_name_list_same_address` (how many rental-list names
carry a debtor's name key, of the claim's debtor parties in the index and its people's
names, in the parcel's state; and how many of them at the situs or an owner's mailing
address) and `rental_name_list_refs` (each name's ref with `same_name_key_and_address` or
`same_name_key`). Facts only: a same-name match is a lead, never identity, and no column is a
label or a score.

Nearest parcels (`nearest`): from the parcel points the index keeps (supplement
`parcel_points`: each current `parcel_geometry` row's lon, lat and `location_method`), for each
point of the subject parcel the `k` other parcels (setting, 5; `--nearest K`) whose nearest
point is closest by great-circle (haversine) distance on a sphere of radius 6,371,008.8 m
(`distance_m`, rounded to 0.1 m; ties to the lower `parcel_uid`), searched out to `max_m`
meters (setting, 2,000; `searched_m` is the radius reached). A parcel with several points
(several sources) is as near as its nearest point (`point_source_id`, `point_method`). Points
are compared as stored, with no datum shift; no search crosses the antimeridian. Fewer than
`k` come back when fewer lie within `max_m`. `owners` are the neighbours' owners of record as
printed, with refs. A point is the publisher's or the ring centroid (`docs/sources/parcel-geometry.md`),
not the parcel's edge: nearest by point is not adjacency.

Not computed (`not_computed` says so on every parcel): **adjacency** (parcels sharing a
boundary) needs parcel polygons, and no parcel config keeps them (`keep_polygon`), so the
index stores none; a **landlocked** check needs parcel polygons and a road layer, and neither
is loaded.

### Value history (search index `v_value_history`; `--parcel` `values_by_year`)
Every value the index holds for a parcel, one row per value, as the source gives it: never
adjusted by a house price index, an assessment ratio or anything else (the buyer's answers
Q16). Bases are never mixed.
| Basis | From (`source_field`) | `year` |
|---|---|---|
| `appraised` | `parcel_assessment.appraised_total` (the roll's appraised or market total; 0 or less is missing) | the tax year |
| `assessed` | `parcel_assessment.assessed_value` (0 or less is missing) | the tax year |
| `appraised_land`, `appraised_improvement` | `parcel_assessment.appraised_land`, `.appraised_bldg`, as given (0 included: vacant land has no improvement value) | the tax year |
| `sale_price` | `ownership_period.sale_price` (index `ownership_sales`), above 0 | the year of `valid_from` |
| `sale_price` | `instrument.consideration` of a DEED tied to this parcel alone (`--parcel` only: the view does not count parcels per deed), above 0 | the recording year |
| as the source labels it | `value_estimate.value` (index `value_estimates`): `assessed`, `appraised`, `market_estimate`, `sale_price`, `broker_opinion`, with its `provider` | the year of `as_of` |
Every row is the source's current (not superseded) row; every tax year a roll gives is kept.
`year_of` says which year it is (`tax_year`, `sale_date`, `as_of`). `value_summary.latest_year`
is, per basis, the latest `year` with a value of that basis and, over that year's values from
every source: `count`, `sources`, `low`, `high` and `spread` (high minus low). Acreage is
`acres`, as each geometry source states it (`parcel_geometry.acres`).

### Trust facts (search index `trust_facts`; `--show` / `--parcel` `trust_facts`)
Rule `equity.matching.names.trust_facts` (version `TRUST_FACTS_VERSION`, 1). Read from the
printed name (`source_field` `party.raw_name`), upper-cased with spaces collapsed, only when the
name carries a trust word (TRUST, TR, TRS, TRST, TRUSTEE, TRUSTEES, TTEE, TTEES). Each fact
keeps the text it was read from (`printed`). Nothing is inferred: a fact that is not printed
has no row.
| Fact | Value | Definition |
|---|---|---|
| `trust_name` | text | each trust name printed: from the start of the name, or after a comma, semicolon, bracket, C/O, FBO, U/A or U/D, DTD or DATED, or "TRUSTEE(S) / TTEE(S) / TR / TRS OF (FOR, UNDER)", up to the word TRUST (or TR / TRST right after REVOCABLE, IRREVOCABLE, REVOC, IRREVOC, REV, IRREV, LIVING, LIV, FAMILY, FAM) and a trust number printed after it (NO 1234, # 5). Not a name: TRUST after `&` or AND, or before CO, COMPANY, CORP, INC, BANK, NA, NATIONAL, LLC, LTD, ASSOCIATION, FSB, SERVICES, GROUP (a company), DEED OF TRUST, and a name of trust words only (REVOCABLE TRUST) |
| `trust_revocability` | `revocable` / `irrevocable` | IRREVOCABLE, IRREVOC or IRREV printed: irrevocable; REVOCABLE or REVOC, or REV right before LIV, LIVING, TR, TRS, TRST, TRUST, FAM or FAMILY (REV alone may be Reverend): revocable. A string printing both gets both rows |
| `trust_date` | date | a date after DTD, DATED, U/A, U/A/D, UAD, UTD, UDT, U/D or U/D/T: month/day/year (slashes or dashes) or MONTH DAY, YEAR. `value_date` only when the year has four digits and the day exists; otherwise the printed date is kept as text and no date is made of it |
`owner_types` (the source's own owner-type column) is unchanged; these facts come from the name.

### Bankruptcy events (`bankruptcy_event.event`)
Dated by the CM/ECF RSS entry (`equity.adapters.federal.ecf_rss`) or the CourtListener docket
(petition = filing date, closed = termination date). The RSS item gives the CM/ECF event name,
not the docket text, so an event is stored only when that name prints it:
| Event | The entry type prints |
|---|---|
| `petition` | "Voluntary Petition" / "Involuntary Petition" with a chapter |
| `dismissed`, `discharged`, `converted` | an order dismissing the case, an order of discharge, an order converting it to chapter N (a motion is not an order) |
| `stay_relief` | an order granting (or for) relief from the stay or automatic stay, an order terminating, lifting, annulling or modifying it, or "relief from stay granted"; a co-debtor stay is not the debtor's stay |
| `reopened` | an order reopening the case, granting a motion to reopen, or "case reopened" |
| `abandonment` | an order granting, authorizing, approving or compelling abandonment, an order of / for / to abandon, or "property abandoned" |
| `lien_avoided` | an order avoiding a lien, granting a motion to avoid one, an order to avoid lien, or "lien avoided" |
For the last four, "Order on Motion for ..." (outcome not printed), a BNC certificate of
mailing, and any entry saying denying, vacating, proposed, reconsider or "motion for order" are
no event. `claims_bar_date`, `stay_began`, `stay_ended`, `schedules_filed` and
`trustee_sale_motion` have no free source: the RSS entry gives no bar date, and CourtListener's
`search_bankruptcyinformation` (chapter, conversion, dismissal, claims bar dates, trustee) is in
its schema but not in its bulk export (checked 2026-12-15).

### Bankruptcy facts (search index `bankruptcy_facts`)
Stored by `compact` (and `pull`) per state in one pass (`equity.bankruptcy_facts`, rule version 1),
shown by `--show` as `bankruptcy_facts` and in fact sheets. A state's bankruptcy cases are the
cases of its bankruptcy courts (`config/courts.yaml`) from every source; a case's filing date
is the earliest of its docket filing date, petition entry and petition event. Names compare as
the bankruptcy screen compares them: `person_name` (no organization, same name key, two or more
words) or `org_name` (both organizations, same `org_key`), named at the end of the rule_id;
every same-name link is a lead, never proof. An alias in a caption ("AKA") is not split.
| Fact | Subject × related | Value | Definition |
|---|---|---|---|
| `prior_bankruptcy_filings` | case × party | number | bankruptcy cases of the state filed before this one (strictly earlier date) under the same debtor name; only when one or more |
| `days_since_prior_bankruptcy_filing` | case × case | number | days from the latest earlier filing of the same debtor name to this one |
| `bankruptcy_trustee` | case × party | text | the trustee as the RSS item prints it |
| `holder_in_bankruptcy` | instrument or case × case | yes | a debt document or judgment case of the state names, as the party owed (document roles other than debtor, borrower, grantor; case plaintiff, creditor, petitioner), a name that is the debtor of a bankruptcy case of the state |
| `company_officer_in_bankruptcy` | party × case | text (the role) | an organization debtor of the state (debt document debtor, borrower or grantor; judgment defendant) whose registered business (same `org_key`, same state) has a person in a role whose name is the debtor of a bankruptcy case of the state: the reverse of the screen's `bankruptcy_affiliates` |
| `co_owner_in_bankruptcy` | parcel × case | text (the owner's name as printed) | a parcel with two or more owners of record by name (distinct name keys among its `owners`; a joint owner string printed as one party counts once), one of whom has the name of the debtor of a bankruptcy case of the roll's state; cites the matching owner records, the other owners, the debtor record and the case. A lead that a co-owner may be in bankruptcy, not proof; the action gate does not read it (`--parcel` and fact sheets show it) |
Each row also carries `state`, `match_key` and `case_filed_on`. These names are not in
`derived_fact`'s CHECK list: moving them there needs a migration that adds the six.

### Same-name bankruptcies (`same_name_bankruptcies`, search index `bankruptcy_coverage`)
The count on `leads` and `court_judgments`: distinct bankruptcy cases in the state's bankruptcy
courts whose debtor has the lead's name key, from the national docket file and the court feeds,
whether or not the petition itself was seen; joint captions and aliases (AKA, DBA) are split. A
trustee or creditor of that name is not counted. An organization also counts under the same name
with another legal form or none (`org_key`). A lead to check, never proof.

A count of 0 means "none" only as far as the courts were checked. `bankruptcy_coverage` notes
that per court and per stored table with counts (`counted`), as of the start of that table's
build; the check reads the oldest. Per court,
`checked_through` is the end of its unbroken feed run (only weekends and federal holidays
missing) when that run holds a petition (some courts' feeds never print one) and reaches
back to the end of the national history (`history_to`: the court's last filing, no later than
the median court's); otherwise it is `history_to`; NULL when
no history is loaded. The feeds hold about a day, so days when they were not read are a gap
until the next quarterly national file covers them. The collect check passes a 0 only when the
state's earliest `checked_through` is within `bankruptcy_max_age_days` of today.

### Docket events (search index `docket_events`; `clock_event`, `judgment_event`, `judgment_detail`)
A docket entry is classified only by what its text prints, by the keyword table of its court's
config (`docket_events` in `config/courts_state/<court>.yaml`, read by `equity.docket_events`,
rule version 1): within a family the first matching rule wins, a family's `exclude` keeps
requests, responses and (where set) denials out of it, and an entry no rule takes is a docket
entry only. No event is ever read from the absence of an entry. Tables exist for the courts
whose dockets are loaded with text: `fl.citrus.civil` (every family) and
`fl.hillsborough.garnishment` (writs of garnishment filed and issued). The loaded TX and IN
court sources write no docket entries (Harris District and JP extracts carry the case's
disposition and an undated status; the Hamilton judgment books carry judgments only), so they
have no table. Stored by `compact` and `pull` in the search index table `docket_events` (one row
per entry and family: `family`, `event`, `judgment_event`, `judgments_before` = the case's
judgments in the index entered on or before the entry, `config`, `rule_version`, `text`) and
shown by `--show` as `docket_events`.
| Family | Event | The entry prints |
|---|---|---|
| clock | `clock_event.event` values | a suggestion or notice of bankruptcy (`bankruptcy_stay_began`), relief from or lifting of a stay (`stay_lifted`), a notice of appeal (`appeal_filed`), an order staying execution (`enforcement_stayed`); an appellate decision (family appeal) is also `appeal_decided`. Fl.citrus.civil writes them as `clock_event` rows of each judgment of the case entered on or before the entry |
| enforcement | `execution_writ` | a writ of execution (alias, pluries), with no word that it issued |
| | `execution_writ_issued` | a writ of execution issued; fl.citrus.civil also writes `judgment_event` `execution_issued` for the case's only judgment entered on or before it |
| | `execution_returned` | a return of a writ of execution, outcome not printed |
| | `execution_returned_unsatisfied` | an execution entry that says unsatisfied, nulla bona or no property found |
| | `execution_returned_satisfied` | a return of execution that says satisfied or paid in full |
| | `execution_satisfied` | a satisfaction of a writ of execution |
| | `levy` | a (sheriff's) notice of levy |
| | `garnishment_writ`, `garnishment_writ_filed`, `garnishment_writ_issued` | a writ of (continuing) garnishment; filed or issued when the entry says so (a prejudgment writ and a motion for a writ are not taken) |
| | `garnishment_answer` | the garnishee's answer to the writ |
| | `garnishment_answer_nothing_held` | a garnishee's answer that says not indebted, no funds, no money, holds nothing, not employed or no property |
| | `garnishment_judgment` | a final judgment of or in garnishment, or against the garnishee |
| | `garnishment_judgment_vacated` | an order vacating or setting aside a judgment of garnishment |
| | `garnishment_dismissed` | an order dissolving, dismissing or releasing a writ of garnishment (or granting a motion to), a writ dissolved or dismissed, a notice of dismissal or release of the garnishment |
| | `garnishment_satisfied` | a satisfaction of a judgment or writ of garnishment |
| vacate | `vacate_motion_filed` | a motion to vacate or set aside a judgment (not a clerk's default) -> `judgment_detail.vacate_motion_on`, the first one on or after the judgment |
| | `vacate_granted`, `vacate_denied`, `vacate_withdrawn` | an order granting the motion or vacating the judgment, an order denying it (or "... - DENIED"), a notice withdrawing it -> `judgment_detail.vacate_result` `granted` / `denied` / `withdrawn`, the latest one |
| appeal | `appeal_affirmed`, `appeal_reversed`, `appeal_modified`, `appeal_dismissed` | a mandate, opinion or appeal entry that says affirmed, reversed, affirmed or reversed in part or modified, or the appeal dismissed -> `judgment_detail.appeal_result`, the latest one; `appeal_filed_on` is the first clock `appeal_filed` |
`judgment_detail`'s vacate and appeal columns are filled only from entries tied to the
judgment (its case's only judgment entered on or before the entry) and dated on or after it; a
column no entry states stays empty, never `pending`. The enforcement events have no lake table
with that vocabulary (no migration adds one), so they live in the search index only.

### Judgment clocks (`judgment_clock`)
One row per judgment and clock (`judgment_life`, `lien_life` per county, `execution`):
`started_on`, `deadline` under the cited rule (`rule_ref`), and `days_to_deadline` = deadline
minus as-of (negative: past). Empty deadline when no owner-approved rule is loaded. Events that
may pause a clock are stored as facts in `clock_event`; whether they do is the rule's
question.

### How the derived facts are computed
`equity.matching.derived_facts` fills `derived_fact` in every match run (its docstring states
each computation in full). Points the one-line definitions above leave open:
- **The debtor on a deed.** A deed's grantor (or grantee) is a debt's debtor, or a case's
  defendant, when the names agree (a person name key of two or more words, or the same
  organization name) and the deed is tied to them one of two ways, which the rule id names:
  `.matched_parcel` (the debtor is auto-matched to the deed's parcel) or `.same_county` (the
  parcel is in the debt's or case's county).
- **A judgment** is a debt whose source's kind has `legal_form = court_judgment`.
- **Residential** and **name order** (for surnames) come from written code tables per
  source, `config/derived_facts.yaml`; a source not listed gives no rows for those facts.
- **as_of** is the latest recording or entry date among the run's debts, deeds and mortgages.
- `parcel_acquired_days_after_judgment_recorded` needs a deed source and a judgment recording
  in the same county (judgment_lien_filing); the Florida indexes that record Citrus judgments
  carry no parcel id, so those runs give no rows.
- **Not computed yet**, for want of data: the four sale and surplus facts (no forced
  sales or surplus claims loaded) and `index_document_mismatch` (no document images).
- **Not defined yet:** per-parcel building facts (building count, total and largest footprint,
  height). They need parcel polygons to join `building_footprint` centroids to, and no adapter
  loads `parcel_geometry` (docs/sources/building-footprints.md).

## Searches (where opinion lives)
Saved searches are files in `config/searches/` (one per search: its parameters and one
SELECT over a run's tables), run by `equity.rules.searches` into
`data/derived/<run>/searches/<name>.parquet`. A file with `over: index` is one SELECT over the
search index instead (records no run carries: cases with no judgment, a mortgage's lender,
scheduled forced sales), run by `uv run python -m equity.rules.searches --index --search
<name> --param state=OH` into `data/derived/index/searches/<name>.parquet`; its `state` is
required (null selects nothing). Examples of the buyer's screens, written as searches:
| Screen | Search |
|---|---|
| Expired but never released | `lien_status.status = no_release_found` and `days_to_deadline < 0` (or `days_past_maturity > N`) |
| Lien that may have survived a sale | `lien_recorded_during_debtor_ownership` and `deed_out_days_after_lien > 0` and not `release_after_deed_out` |
| Property where the judgment isn't recorded | `judgment_recorded_in_parcel_county = false` on a `confirmed` parcel (`judgment_not_recorded_where_owned`) |
| Transfer to a related party | `deed_days_after_suit_filed` between −365 and 365, and (`grantee_shares_mailing_address` or `grantor_holds_grantee_registry_role` or `deed_consideration < X`) |
| Deed out shortly before a petition | the `before_petition` badge on `transfer_flags` (`equity.matching.transfers`): a deed the debtor granted after the debt, with `days_before_petition` (the debtor's earliest name-matched petition filed on or after the deed: its filing date minus the deed's recording date, as `deed_days_before_petition` counts it; `petition_case_uid` is that case) at most `rules.yaml` `transfer_flags.petition_lookback_days` (the owner's setting; 11 U.S.C. 548(a)(1) reaches back two years). Unknown while the setting is unset or the run loads no bankruptcy source; never a default |
| More than one home | `residential_parcels_owned > 1` (`more_than_one_home`; residential land use read per owner source from its publisher's code table, `config/derived_facts.yaml` `residential_land_use`: NY, OH, IN, FL, TX, NJ, WA, MA, MI, and some PA, GA, SC, CA and LA counties) |
| Homestead assumed, residential | a residential parcel (`parcel_land_use`) with no `homestead_exemption_on_parcel` value at all, `owner_mailing_address_is_situs` yes, tied by an auto match to a debt whose debtors of record are people only; manufactured homes shown (`homestead_assumed_residential`; the assumption is the search's, nothing is stored) |
| Lienholder no longer active | `lender_registry_status` not active on a mortgage with no matched release (`lender_not_active`) |
| Owner records disagree | `owner_sources_disagree = true` (`owner_sources_disagree`) |
| Unmatched instruments | `instrument_unmatched = true`, oldest first (`unmatched_instruments`) |
| Unmatched releases | `release_matches_no_lien = true`, by what each cites (`unmatched_releases`) |
| Claim holder no longer active | `holder_registry_status` not active on an unpaid claim (`holder_not_active`) |
| Insider lienholder | `lender_related_to_debtor` on a mortgage with no matched release (`insider_lender`) |
| Debts owed to the debtor | `debtor_named_as_creditor` rows with the record's amount and release, and the debtor's own unpaid claims first (`debtor_holds_receivable`; `include_released`, `min_own_open_amount` settings). `--show` lists the same for any party as `held_as_creditor` (creditor, lender, assignee or plaintiff on a document or case under the same name key, and the vendor, role grantor, on a `LAND_CONTRACT`), and a lead's fact sheet (`equity.facts`) carries those rows for its debtor records, each cited by the party's ref and the record's uid |
| Insider secured party | UCC financing statements whose secured party, compared as sorted name words, is a company the filing's debtor is linked to (`debtor_companies`, `decisions` a setting, auto) or a person in that company's registry roles (`ucc_secured_party_related`). A deed by a company after its registry dissolution date is not built: no registry source loads a status date |
| Documents against an open mortgage | `mortgage_later_instrument` on a mortgage with no matched release (`mortgage_later_documents`) |
| Same-lender refinance | `same_lender_mortgage_days_from_release` within `max_days` (setting, 90) of the release (`same_lender_refinance`) |
| Open mortgage, same lender before | over the search index: an unreleased MORTGAGE or DEED_OF_TRUST of `state` (no `releases` or `satisfies_judgment` reference points at it, `doc_type_raw` not ending "(satisfied)") on a parcel (`instrument_parcels`) where a MORTGAGE or DEED_OF_TRUST of the state recorded on an earlier day names a lender of the same name. "Same lender" means a party in `lender_roles` (setting: lender, beneficiary) on each document whose names are equal under one key: two organizations by `org_key` (the `name_key` words, punctuation and legal-form words dropped, so `BANK, N.A.` = `BANK NA`; placeholders never match), two other records by `name_key` when neither carries a `name_flag`; an organization never matches a person, and an assignee of record is not read. One row per (open mortgage, parcel, earlier mortgage) with `days_prior_to_mortgage`, whether the earlier one is released (`prior_released`, `prior_release_ref`, and `days_mortgage_to_prior_release`, the release's recording date minus the open mortgage's) and `match_label` `same_lender_name`. It does not say which it is: a refinance whose earlier loan was paid by the new one (its release may be missing or late, so it looks open) or two loans that stack (a first and a second); both refs are there to read. `max_days_between` (setting, null: any gap) caps the days between the two; `parcels` (null: all) narrows to a list. Computed when the search runs, no stored fact; the lead fact sheet (`equity.facts`) lists the rows per parcel as `open_mortgages_same_lender_prior` (`open_mortgage_same_lender_prior`) |
| Possible successor company | `company_formed_after_debt` (`possible_successor_company`) |
| Transferred, then sold on | `grantee_resold_days_after` on a deed to a tied grantee (`transfer_then_resale`) |
| Claim-per-row lead list | unpaid claims in `claims.parquet` (`is_claim`, not `released`), largest balance then oldest (`open_claims`; `min_amount` a setting) |
| One creditor's claims summed | unpaid claims grouped by the creditor of record's name as written (`claims_by_creditor`; `min_total` a setting) |
| Paid one, still owes | a debtor with `min_paid` or more released or satisfied claims and `min_open` or more unpaid ones (`paid_once_still_owes`; thresholds settings, signals left out) |
| Dismissed bankruptcy, open claims | unpaid claims of a debtor whose name matches a bankruptcy case in `statuses` (setting: `dismissed`), with the petition date and whether the claim predates it (`bankruptcy_dismissed_open_claims`; the match is name-only, every row a lead) |
| Creditors per debtor | distinct creditors of record (names as written) on a debtor's unpaid claims, `min_creditors` or more (`creditors_per_debtor`) |
| Unmatched, largest first | the unmatched list with amount and kind, largest first (`unmatched_by_amount`; `min_amount` a setting) |
| Split or limited title | auto-matched debtor parcels whose `owner_tenancy` is in `tenancy_forms` (setting: life estate, tenancy in common) (`split_title_debtor_parcels`) |
| Commercial judgment | unpaid court judgment of `min_amount` or more (setting, $30K) whose debtor is a business (`debtor_party_kinds` has `org`), or whose `case_type` / `nature_of_suit` as the court prints them match `commercial_text_regex` or `commercial_nos` (FJC contract codes 110-196) and not `consumer_text_regex`, outside `exclude_court_levels` (small claims, justice); optionally any judgment of `large_consumer_min` or more. Each test is its own column (`commercial_judgments`; every list and pattern a setting, no stored label) |
| Default judgment on owned land | unpaid court judgment with `entry_method = default` (from `judgment_detail`) and an auto-matched parcel, largest first, with `defendant_represented` (`default_judgments_on_owned_land`; `min_amount` a setting) |
| Lapsed UCC filing | UCC financing statement past the lapse date its filing office states, not terminated, with the same debtor's open claims where the run links the debtor to a person (`lapsed_ucc_filings` over `ucc_filings`; the latest lapse date any loaded row of the filing prints, so a continuation counts once a row printing the moved date is loaded: CT prints the current date on every row and is rebuilt weekly, OR's current secured-party list is polled; a continuation filed after the last fetch can still have moved it; a termination counts only where loaded (CT UCC terminations and releases, CO); `min_days_past_lapse` a setting) |
| Review queue by value | review-only matches (`likely`); first those with a fact, as yes/no sort keys in a fixed order and never weighed against each other (no score column): `parcel_reached_auto` (the lead parcel: the debtor's person already reaches it over auto links, `person_reach` strength auto), `may_have_survived_sale` (the three facts of `lien_may_have_survived_sale`, releases loaded), `deeded_after_debt` (`deed_out_days_after_lien`, shown); then largest parcel value, then lien amount; `value_rank` ranks by value alone (`review_by_value`; `min_value` a setting) |
| Days left on a judgment clock | per unpaid claim of a judgment kind (`debt_kinds` setting: court judgment, recorded judgment or lien) in a run whose state has a `config/sol.yaml` rule that counts (statute and confirmer): `deadline` = `claim_on` + `judgment_enforceable_years` (clock `enforce`) or + `lien_years` (clock `lien`), `days_left` = deadline − `as_of` (setting: `today`, the day the search runs, or a date), `band` past (< 0), within (0 to `within_days`, setting 180) or current. Computed when the search runs, never stored; every row carries the rule's `statute`, `confirmed_by` as written and `verification` (`unverified` while confirmed_by says unverified research: every entry today). A renewal or revival of record is not applied (`days_left_bands`; the `sol_rule` and `run_info` views come from `equity.rules.searches`, not the run folder) |
| Seniors likely lower | an unreleased mortgage (`lien_status`, not `release_matched`) on a parcel matched (`decisions` setting: auto) to a debtor with an unpaid claim, recorded before that claim (larger `lien_age_days`), showing a sign the balance is below the amount recorded: age at least `min_age_days` (setting, 3653) or at least `min_partial_releases` (setting, 1) partial releases (`mortgage_later_instrument` partial_release); `days_past_maturity` shown. Signs are columns; no balance is estimated (`seniors_likely_lower`). A later same-lender mortgage on an open mortgage's lot is not a column: the run states that fact only for released mortgages and carries no lender names to compare; over the search index, `open_mortgage_same_lender_prior` lists open mortgages with an earlier same-lender mortgage on the parcel |
| Debtor is a plaintiff | `debtor_named_as_creditor` with role `creditor_of_record` on a court judgment of the run (its creditor, or its plaintiff where the court records only plaintiff and defendant), unsatisfied unless `include_released`, with the debtor's own unpaid claims (`debtor_is_plaintiff`; name only, every row a lead; cases with no judgment against a debtor of the run are not in its tables, `--show` lists them as `held_as_creditor`) |
| Role holder of a debtor company owns parcels | a company debtor's registry entity (`debtor_companies`, `link_rules` setting: the two org-name rules, auto, not ambiguous unless `include_ambiguous`), its role holders in `roles` (setting: registered agent, member, manager, officer, director) and the parcels each owns by the run's `officer_owner` link (same person name at the filing address) and `owns` edge (`graph_edges`). Hub agents are left out: a name that is registered agent of more than `max_agent_entities` (setting, 10) entities of the run's registries (`agent_entities`, counted by name key) (`registered_agent_owns_parcels`) |
| Unclaimed property of an inactive holder | not built: the unclaimed-property lists (`config/person_lists/`, category `unclaimed_property`) load the owner or payee only, never the holder as a party, and none of them reaches a match run's tables, so no holder can be looked up in a registry. Needs a source that loads the holder (CA SCO, OK and TX print HOLDER_NAME) and a run step that carries the list rows |
| One owner owes on shared title | `owner_tenancy` in (entireties, spouses, joint_survivorship, community) and `co_owner_on_same_judgment = false` (`one_owner_owes_on_shared_title`) |
| Renewal deadline coming up | `days_to_deadline` between 0 and 180 |
| Surplus with an unclaimed junior | `junior_liens_without_surplus_claim > 0` and `days_to_surplus_deadline` ≥ `min_days_left` (setting, 1), with `surplus_minus_junior_liens` (`surplus_with_junior_of_record`) |
| Tax debt beside value | over the search index: per parcel of `state`, open recorded tax liens (`TAX_LIEN_STATE`, `TAX_LIEN_FEDERAL`, no release pointing at them) with their stated amounts and refs, delinquent-tax listings (refs and last date seen; the lists print no amount) and the latest tax-sale stage that prints an amount, beside the parcel's latest-year value as the source gives it (appraised, else assessed, with `value_basis`, `value_tax_year`, `value_source_id`; never adjusted); `tax_lien_amount_to_value` only when every lien states an amount, no band on it (`tax_lien_vs_value`; `min_tax_lien_amount`, `include_listed_only` settings) |
| Sale coming up, juniors of record | over the search index: a `forced_sales` row of `state` with status in `statuses` (setting: scheduled, postponed) and `scheduled_on` ≥ `as_of`, on a parcel the list names, with the open liens of record on that parcel (mortgages and debt documents; not lis pendens, not `TAX_LIEN_STATE`): recorded after the enforced lien where the list names it and its recording is loaded (`liens_basis` `junior_by_recording_date`; same day left out), else every open lien with `liens_basis` `order_unknown` (kept while `include_order_unknown`); the value as given, never adjusted. Recording order is not priority (`upcoming_sale_with_junior`) |
| Debtor suing, no judgment yet | over the search index: a lead of `state` with `open_debts` > 0 (`grades`, `min_open_debt_amount` settings) whose name key is a plaintiff or petitioner (`case_roles`) on a non-bankruptcy court case with no judgment row, no closing date and a printed status not matching `closed_status_pattern` (setting: dismissed, settled, closed, disposed, withdrawn, transferred); every row a `name_match_lead` with the case, plaintiff and defendant refs (`debtor_plaintiff_pending`; a judgment won is `debtor_is_plaintiff`) |
| Debtor holds a mortgage or land contract | over the search index: a lead of `state` with `open_debts` > 0 (`grades`, `min_open_debt_amount` settings) whose name key (no name flag, a source of the state not restricted) is the lender (`lender_roles`, setting: lender) on a `MORTGAGE` or `DEED_OF_TRUST`, or the vendor (`vendor_roles`, setting: grantor) on a `LAND_CONTRACT`, with no release or satisfaction pointing at it (kept with `include_released`), on a parcel no owner of record of the same name key owns (kept with `include_own_parcels`; a document tied to no parcel is kept). A note receivable the debtor may hold; every row a `name_match_lead` citing the lead, the holder record, the document, its parcels and its obligors (borrower, grantee, mortgagor, debtor roles) as printed (`debtor_holds_mortgage_or_contract`) |
| Lender sued the mortgagor | over the search index: an unreleased mortgage or deed of trust of `state` whose lender (`lender_roles`) has the name of a plaintiff on a later-filed court case of the state that names, as defendant, a party with the borrower's name (`borrower_roles`); organizations by `org_key`, others by name key with no name flag; the lender of record only (assignees not read); computed when the search runs, every row a `name_match_lead` citing mortgage, lender, borrower, case, plaintiff and defendant (`lender_sued_mortgagor`) |
| Court renewal not recorded (or the reverse) | from `court_land.renewal_dates` (the lake rule rows, the `court_land` view `equity.rules.searches` adds): `court_only` when the court shows a renewal (`court_renewals > 0`), none is recorded (`land_renewals = 0`) and the judgment has a recorded judgment; `land_only` when a renewal is recorded and the court shows none. Dates, events, documents and `court_source_renewal_events` shown; a side with no date is none loaded, not none happened (`court_renewal_unrecorded`; `side` a setting) |
| Court and land satisfaction dates differ | from `court_land.satisfaction_dates`: `court_only` (court satisfaction date, no recorded one), `land_only` (recorded, no court one) or `both` when both are dated and `abs(land_minus_court_days)` > `max_gap_days` (a setting, unset by default: then only the one-sided rows). `court_source_satisfied_events` shown (0: the court source loads no satisfactions); nothing says which side is right (`court_land_satisfaction_gap`; `side` a setting) |
| Unusual links | nine searches over the search index that tie a debtor to someone the debt does not name (`two_debtors_co_own_parcel`, `co_borrower_not_on_debt`, `ucc_co_debtor_not_on_debt`, `grantee_at_debtor_company_address`, `debtor_companies_share_address`, `debtors_repeatedly_together`, `debtor_on_permit_for_others_land`, `garnishee_in_other_cases`, `debtor_company_sponsors_plan`): name or address leads, never liability; see `docs/unusual_links.md` |
| Lead minimum | `people.open_claim_amount` ≥ $30,000 (a search setting, not stored; `lead_minimum`) |
| Involuntary-bankruptcy inputs | `open_claim_count` ≥ N and `open_claim_amount` ≥ the 11 U.S.C. 303(b) amount, with judgment counts (`involuntary_bankruptcy_inputs`) |
