-- Derived facts for parcels linked to a person at confirmed level:
--   owner_mailing_address_is_situs  the listed owner mails to the parcel's own situs address
--   parcel_census_tract             the 2020 census tract the Census geocoder places the situs in
--   nearest_power_plant_km          great-circle distance to the nearest EIA-860 plant (V0054)
--   parcel_tract_in_qoz_2027        that tract is on Treasury's 2027 Opportunity Zone list
--                                   (area_fact, vintage qoz_2027)
-- related_kind gains 'facility' (the plant).

-- DuckDB cannot alter a CHECK constraint: rebuild derived_fact with the wider fact list.
CREATE TABLE derived_fact_v0056 (
    row_id       VARCHAR PRIMARY KEY,
    run_id       VARCHAR NOT NULL CHECK (run_id <> ''),
    rule_id      VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version VARCHAR NOT NULL CHECK (rule_version <> ''),
    subject_kind VARCHAR NOT NULL CHECK (subject_kind IN ('party', 'entity', 'parcel', 'instrument', 'judgment', 'case', 'sale', 'business', 'claim_holder')),
    subject_id   VARCHAR NOT NULL CHECK (subject_id <> ''),
    related_kind VARCHAR CHECK (related_kind IS NULL OR related_kind IN ('party', 'entity', 'parcel', 'instrument', 'judgment', 'case', 'sale', 'business', 'facility')),
    related_id   VARCHAR,
    fact         VARCHAR NOT NULL CHECK (fact IN ('deed_days_after_suit_filed', 'deed_days_after_judgment', 'deed_consideration', 'grantee_shares_mailing_address', 'grantee_shares_surname', 'grantor_holds_grantee_registry_role', 'grantee_company_age_days', 'grantor_still_mailing_address', 'lien_age_days', 'lis_pendens_age_days', 'days_past_maturity', 'lien_recorded_during_debtor_ownership', 'deed_out_days_after_lien', 'release_after_deed_out', 'new_mortgage_after_deed_out', 'judgment_recorded_in_parcel_county', 'parcel_acquired_days_after_judgment_recorded', 'surplus_minus_junior_liens', 'junior_liens_without_surplus_claim', 'days_to_surplus_deadline', 'winning_bid_minus_debt', 'residential_parcels_owned', 'homestead_exemption_parcels', 'counties_with_parcels', 'counties_with_judgment_recorded', 'judgments_against', 'judgments_satisfied', 'judgments_assigned', 'judgments_renewed', 'days_since_last_satisfaction', 'co_owner_on_same_judgment', 'owner_tenancy', 'owner_sources_disagree', 'lender_related_to_debtor', 'lender_registry_status', 'mortgage_later_instrument', 'same_lender_mortgage_days_from_release', 'company_formed_after_debt', 'debtor_address_at_company_parcel', 'homestead_exemption_on_parcel', 'grantee_resold_days_after', 'company_control_people', 'obligor_class', 'name_frequency_in_state', 'holder_registry_status', 'index_document_mismatch', 'instrument_unmatched', 'debtor_named_as_creditor', 'debtor_borrower_not_owner', 'lender_took_title_days_after', 'deed_between_judgment_filings', 'lien_recorded_days_before_petition', 'deed_days_before_petition', 'mers_named', 'assignment_names_assignee', 'release_party_in_assignment_chain', 'lis_pendens_names_prior_holder', 'release_matches_no_lien', 'mortgage_same_day_as_deed_to_borrower', 'owner_mailing_address_is_situs', 'parcel_census_tract', 'nearest_power_plant_km', 'parcel_tract_in_qoz_2027')),
    value_num    DOUBLE,
    value_bool   BOOLEAN,
    value_date   DATE,
    value_text   VARCHAR,
    as_of        DATE NOT NULL,
    citations    JSON NOT NULL CHECK (json_array_length(citations) >= 1),
    CHECK ((related_kind IS NULL) = (related_id IS NULL)),
    CHECK ((value_num IS NOT NULL)::INT + (value_bool IS NOT NULL)::INT
           + (value_date IS NOT NULL)::INT + (value_text IS NOT NULL)::INT = 1)
);
INSERT INTO derived_fact_v0056 SELECT * FROM derived_fact;
DROP TABLE derived_fact;
ALTER TABLE derived_fact_v0056 RENAME TO derived_fact;
