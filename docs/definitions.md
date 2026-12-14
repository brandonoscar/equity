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

`restricted_kinds`: kinds in a privacy category (child support, medical); now
`child_support_warrant`. Shown on a parcel's lien list only; never in exports, letters or
searches across people: `resolve.restricted_filter` keeps their debts out of every people run,
and the search tooling's filters keep them out of searches (docs/search.md "Restricted debt
kinds").

### Lien status (`lien_status.status`)
| Value | Definition |
|---|---|
| `release_matched` | a recorded release is matched to the lien by a written rule (`mortgage_status`: it cites the lien, or names its borrower on the same lot) |
| `no_release_found` | no release matched, and releases are loaded for the lien's county for its whole life (`record_coverage`; interim rule in `matching/lien_status.py`) |
| `releases_not_loaded` | no release matched, and releases are not loaded for that county and period, so nothing can be said |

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

### Other stored categories
| Column | Definition |
|---|---|
| `title_vesting.tenancy_form` | the form of ownership the deed or roll states: `entireties`, `joint_survivorship`, `in_common`, `community`, `community_survivorship`, `life_estate`, `remainder`, `trust`, `company`, `estate`, `sole`; `spouses` when it says the owners are married (H/W, ET UX) without naming a form; `unknown` when it states nothing. From a roll's owner string (ingest.title_vesting) one plain name is `unknown`, never `sole`, and `valid_from` is the roll's date |
| `title_vesting.share_stated` | the deed or owner string states the owner's share ("1/2 INT", "UND 1/3", "25%"); `share_pct` is empty otherwise (never an assumed equal split) |
| `debtor_summary.equity_share_est` | `equity_est` times `stated_share_pct`: the share every parcel the debtor is matched to states for the matched owner (latest roll); empty when any parcel states none or the shares differ (never an assumed split) |
| `instrument_terms.amount_basis` | `actual`: the amount is printed in the record; `estimated`: computed from printed numbers, method in `amount_method`; `unknown`: no amount printed |
| `instrument_fact.fact` | a status the source publishes about the instrument, copied as given from `source_field`: `hearing_status` and `hearing_result` (the tribunal's case status and decision), `penalty_imposed` and `paid_amount` (dollars), `compliance_status` (e.g. paid in full, docketed), `charge_description` (the first charge); on eviction sources (debt kind `eviction`) `hearing_status` is the court case status, `hearing_result` the judgment-for party or the disposition, and `compliance_status` the Sheriff's status of the warrant or writ (Received, Executed, Cancelled - Paid, Served...), each as published. On sales files and transfer declarations (V0041): `sale_qualified` (the source's own qualified, arm's-length or valid indicator: Q/U, Yes/No, T/F), `sale_validity` (the source's sale validity or qualification code or text, e.g. 'H-UNQUALIFIED - FORCED SALE', 'LOVE AND AFFECTION SALE'), `parcels_in_sale` (number of parcels the source says the sale conveyed), `multi_parcel_sale` (the source's Y/N flag), `outstanding_mortgage` (Illinois PTAX-203 line 15: dollars of mortgage the property stays subject to, as declared; stored only above 0.00), and `related_party_sale`, `court_ordered_sale`, `sale_in_lieu_of_foreclosure` (PTAX-203 boxes 10b, 10d, 10e; stored only when checked, so no row means unchecked). None says a sale was or was not at arm's length, only what the source said; codes are each source's own and are not mapped to one scale. On building permits, rental licences and short-term rental registrations (V0042): `permit_status` (the permit's, licence's or registration's status: issued, finaled, expired, active...), `work_class` (the source's class or type of work: new, alteration, roof, HVAC...), `square_feet`, `dwelling_units`, `units_added` and `units_removed` (numbers as the source gives them for the work or the registration; `source_field` names the column, e.g. a total, added or project square footage). A 0 the source prints is stored as 0; a blank writes no row. Status and work words are each source's own, not mapped to one list |
| `instrument.legal_desc_raw` (eviction sources) | the premises the case or notice is about, as printed (`property_address` in the source config: street, city, state and ZIP joined); a block-level address ('700 Block Of ...') is kept as text only, with no address row. The tenant living there is never stored |
| `value_estimate.basis` | `assessed`, `appraised`, `market_estimate`, `sale_price`, `broker_opinion`, as the source labels it; never converted or adjusted |
| `judgment_detail.entry_method` | as the docket states it: `default`, `consent`, `agreed`, `summary`, `trial`, `arbitration_award`, `confession`, `other`, `unknown` |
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
| `unit` | `count`, `usd` (dollars), `usd_per_month`, `usd_per_year`, `year` (a calendar year) |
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

**HUD and LSC measures:**
| Measure | Source | Definition |
|---|---|---|
| `fmr_0br`, `fmr_1br`, `fmr_2br`, `fmr_3br`, `fmr_4br` | HUD FMR (`FMR_0BDR` ... `FMR_4BDR`) | Fair Market Rent for a unit with 0 (efficiency) to 4 bedrooms in the FMR area, for the fiscal year: HUD's estimate of the 40th percentile gross rent (shelter rent plus all tenant-paid utilities except telephone, cable or satellite television and internet) of standard-quality rental units (24 CFR 888.113), `usd_per_month` |
| `safmr_0br`, `safmr_1br`, `safmr_2br`, `safmr_3br`, `safmr_4br` | HUD Small Area FMR (`SAFMR_0BR` ... `SAFMR_4BR`) | the same, calculated by HUD for a ZIP code within a metropolitan FMR area (`geo_type zip`, `parent_geoid` the FMR area), `usd_per_month` |
| `eviction_filings` | LSC Eviction Tracker (`filings_count`) | residential eviction cases filed in the county's courts in the month, as LSC's Civil Court Data Initiative counts them from court records; a filing is a case filed, not an eviction carried out or a judgment |

## Document types added in V0040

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
| `judgment_recorded_in_parcel_county` | judgment × parcel | yes/no | the judgment has a docketing, certified copy, abstract, certificate, transcript, renewal, revival or registration recorded in the parcel's county; written only for counties whose land-record filings the judgment's source loads (elsewhere: unknown, no row) |
| `parcel_acquired_days_after_judgment_recorded` | judgment × parcel | number | days from the judgment's recording in the county to the debtor's deed into the parcel |
| `surplus_minus_junior_liens` | sale | number | surplus amount minus the recorded amounts of liens junior to the foreclosed lien |
| `junior_liens_without_surplus_claim` | sale | number | count of liens junior to the foreclosed lien whose holder filed no claim on the surplus |
| `days_to_surplus_deadline` | sale | number | surplus claim deadline minus as-of date |
| `winning_bid_minus_debt` | sale | number | winning bid minus the amount of the lien or judgment foreclosed |

### People and companies
| Fact | Subject | Value | Definition |
|---|---|---|---|
| `residential_parcels_owned` | entity | number | parcels with a residential land use linked to the entity at `confirmed` level (directly or through companies it holds a registry role in) |
| `homestead_exemption_parcels` | entity | number | of those, parcels with a homestead exemption on the tax record |
| `counties_with_parcels` | entity | number | distinct counties of those parcels |
| `counties_with_judgment_recorded` | entity | number | distinct counties where a judgment against the entity is recorded (people with a judgment from a source that loads land-record filings) |
| `judgments_against` / `judgments_satisfied` | entity | number | judgments naming the entity as debtor; of those, satisfied, released or vacated by the docket or a recorded document |
| `judgments_assigned` / `judgments_renewed` | entity | number | of those judgments, the ones a record says were assigned to a new holder, or renewed or revived; zero means none is loaded |
| `days_since_last_satisfaction` | entity | number | as-of date minus the latest satisfaction date |
| `co_owner_on_same_judgment` | parcel × judgment | yes/no | every owner of the parcel is a debtor on the judgment |
| `lender_related_to_debtor` | instrument × party | text | how a lender of a mortgage on the debtor's parcel is tied to the debtor: `debtor_name` (the debtor itself) or `debtor_company` (a company the debtor is linked to at confirmed level) |
| `lender_registry_status` | instrument × business | text | the registry status (as printed: active, inactive, dissolved, ...) of the one registry entity a mortgage lender's name names |
| `mortgage_later_instrument` | instrument × instrument | text | the ref type of a document recorded against a mortgage that does not close it: `partial_release`, `assigns`, `modifies`, `extends`, `subordinates`, `corrects`, `re_records`, `substitutes_trustee` |
| `same_lender_mortgage_days_from_release` | instrument × instrument | number | for a released mortgage: the later mortgage on one of its lots from a lender with the same name key, the one nearest the release; its recording date minus the release's (negative when recorded first) |
| `company_formed_after_debt` | debt × business | number | days from a debt to the formation of a registry entity run (member, manager, officer, director) by the person debtor (auto rule) or by a person who runs the debtor's own company at the same address; rule suffix `debtor_officer` / `shared_officer` |
| `debtor_address_at_company_parcel` | party × parcel | yes | the debtor's own address is the situs address of a parcel one of the debtor's companies (auto rule) owns |
| `homestead_exemption_on_parcel` | parcel | yes/no | the latest assessment year with a homestead value says homestead, for a parcel linked to a person at confirmed level |
| `grantee_resold_days_after` | instrument × instrument | number | for a deed a debtor granted: days to the first later deed of the same parcel in which one of its grantees is a grantor |
| `company_control_people` | business | number | distinct people (name key of two or more words) a registry lists as member, manager, officer or director of a debtor's company (auto rule); 1 is a single-person company as far as the registry shows |
| `obligor_class` | party | text | `public`, `religious` or `nonprofit`: the first class in `config/derived_facts.yaml` `obligor_class` whose pattern is in a non-person debtor's name |
| `owner_tenancy` | parcel | text | the form of ownership the owner string states (entireties, joint_survivorship, in_common, life_estate, community, spouses), as written; no row when it states none |
| `owner_sources_disagree` | parcel | yes/no | two owner sources give different owner names for the same date |
| `name_frequency_in_state` | party | number | distinct parties in the state's loaded sources with the same normalized name |
| `holder_registry_status` | instrument or judgment | text | the registry status (active, inactive, dissolved, revoked) of the one registry entity the claim's creditor of record names; assignees are not loaded, so the holder is the creditor the record names |
| `index_document_mismatch` | instrument | text | the fields (date, book/page, amount, parties) where the index and the document image disagree |
| `instrument_unmatched` | instrument | yes/no | a recorded instrument tied to no parcel after every matching rule |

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
- **Not computed yet**, for want of data: `parcel_acquired_days_after_judgment_recorded`
  (the debtor's deed into the parcel: the Florida indexes that record Citrus judgments carry no
  parcel id), the four sale and surplus facts (no forced
  sales or surplus claims loaded) and `index_document_mismatch` (no document images).
- **Not defined yet:** per-parcel building facts (building count, total and largest footprint,
  height). They need parcel polygons to join `building_footprint` centroids to, and no adapter
  loads `parcel_geometry` (docs/sources/building-footprints.md).

## Searches (where opinion lives)
Saved searches are files in `config/searches/` (one per search: its parameters and one
SELECT over a run's tables), run by `equity.rules.searches` into
`data/derived/<run>/searches/<name>.parquet`. Examples of the buyer's screens, written as searches:
| Screen | Search |
|---|---|
| Expired but never released | `lien_status.status = no_release_found` and `days_to_deadline < 0` (or `days_past_maturity > N`) |
| Lien that may have survived a sale | `lien_recorded_during_debtor_ownership` and `deed_out_days_after_lien > 0` and not `release_after_deed_out` |
| Property where the judgment isn't recorded | `judgment_recorded_in_parcel_county = false` on a `confirmed` parcel (`judgment_not_recorded_where_owned`) |
| Transfer to a related party | `deed_days_after_suit_filed` between −365 and 365, and (`grantee_shares_mailing_address` or `grantor_holds_grantee_registry_role` or `deed_consideration < X`) |
| More than one home | `residential_parcels_owned > 1` |
| Lienholder no longer active | `lender_registry_status` not active on a mortgage with no matched release (`lender_not_active`) |
| Owner records disagree | `owner_sources_disagree = true` (`owner_sources_disagree`) |
| Unmatched instruments | `instrument_unmatched = true`, oldest first (`unmatched_instruments`) |
| Claim holder no longer active | `holder_registry_status` not active on an unpaid claim (`holder_not_active`) |
| Insider lienholder | `lender_related_to_debtor` on a mortgage with no matched release (`insider_lender`) |
| Documents against an open mortgage | `mortgage_later_instrument` on a mortgage with no matched release (`mortgage_later_documents`) |
| Same-lender refinance | `same_lender_mortgage_days_from_release` within `max_days` (setting, 90) of the release (`same_lender_refinance`) |
| Possible successor company | `company_formed_after_debt` (`possible_successor_company`) |
| Transferred, then sold on | `grantee_resold_days_after` on a deed to a tied grantee (`transfer_then_resale`) |
| Claim-per-row lead list | unpaid claims in `claims.parquet` (`is_claim`, not `released`), largest balance then oldest (`open_claims`; `min_amount` a setting) |
| One creditor's claims summed | unpaid claims grouped by the creditor of record's name as written (`claims_by_creditor`; `min_total` a setting) |
| Default judgment on owned land | unpaid court judgment with `entry_method = default` (from `judgment_detail`) and an auto-matched parcel, largest first, with `defendant_represented` (`default_judgments_on_owned_land`; `min_amount` a setting) |
| Lapsed UCC filing | UCC financing statement past the lapse date its filing office states, not terminated, with the same debtor's open claims where the run links the debtor to a person (`lapsed_ucc_filings` over `ucc_filings`; a continuation the source does not load can have moved the date; `min_days_past_lapse` a setting) |
| Review queue by value | review-only matches (`likely`), largest parcel value first, then lien amount (`review_by_value`; `min_value` a setting) |
| One owner owes on shared title | `owner_tenancy` in (entireties, spouses, joint_survivorship, community) and `co_owner_on_same_judgment = false` (`one_owner_owes_on_shared_title`) |
| Renewal deadline coming up | `days_to_deadline` between 0 and 180 |
| Surplus with an unclaimed junior | `junior_liens_without_surplus_claim > 0` and `days_to_surplus_deadline > 0` |
| Lead minimum | `people.open_claim_amount` ≥ $30,000 (a search setting, not stored; `lead_minimum`) |
| Involuntary-bankruptcy inputs | `open_claim_count` ≥ N and `open_claim_amount` ≥ the 11 U.S.C. 303(b) amount, with judgment counts (`involuntary_bankruptcy_inputs`) |
