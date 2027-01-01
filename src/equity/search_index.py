"""Search index: one local DuckDB file that indexes the lake for search and ad-hoc SQL.

(Not equity.lake's catalog, data/catalog.duckdb, which holds read_parquet views of the lake.)

The lake is ~450 sources of Parquet parts (local `data/lake/` or the object-storage bucket).
Searching it directly means opening thousands of files per query. The catalog copies only
the columns queries need into a few tables, one source at a time, and remembers each
source's version so a rebuild re-indexes only sources that changed:

    uv run python -m equity.search_index build                 # every built source in data/lake
    uv run python -m equity.search_index build --remote   # read Parquet from object storage
    uv run python -m equity.search_index build --remote --states OH NY --workers 8
    uv run python -m equity.search_index compact          # sort the lookup tables
    uv run python -m equity.search_index status

Tables (every row keeps its source_id; full rows stay in the lake under the same ids):
  sources          source_id, state, version (what was indexed), indexed_at, rows per table
  names            party names: party_id, raw_name, party_kind, name_key, address_id
  name_words       inverted index: word -> name_key, per source (search candidates)
  word_sounds      every indexed word with its Soundex code (typo-tolerant candidates)
  word_edits       each indexed word (4+ letters) under itself and every one-letter deletion
                   of it: a query word's deletions meet it here at one edit (symmetric delete)
  owners           party_id -> parcel_uid (owner_snapshot)
  parcels          parcel_uid, situs_address_id, land use, zoning
  parcel_values    latest assessment per parcel and source
  parcel_acres     the acreage a parcel's geometry source states (parcel_geometry.acres)
  value_history    every current assessment year (appraised and assessed totals); with
                   value_parts, ownership_sales and value_estimates it makes v_value_history
  addresses        address_id -> line1, city, state, zip5, street_key (content-addressed)
  instruments      recorded documents and debt-list items (doc_type, date, amount)
  instrument_parcels  which parcel a document is recorded against (deed, mortgage, lien)
  instrument_parties, cases, case_parties, judgments, businesses, business_roles
  debtor_owner_candidates  v_debtor_owner_candidates stored by compact (fast to filter)
  trust_facts      what each name prints about a trust (name, revocability, date), by compact
  instrument_cases, court_land  rule outputs (recorded document -> court case by printed case
                   number; a court judgment's satisfactions and renewals on each side),
                   loaded with the supplements whenever their files change

name_key is the matcher's key (equity.matching.resolve): upper-case name words, letters and
digits only, without JR/SR/AND/TR/..., de-duplicated and sorted. street_key is the matcher's
street_norm (USPS Publication 28 words). No models: every key is a fixed rule.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import (
    bankruptcy_facts,
    chain_of_title,
    docket_events,
    index_additions,
    legal_lots,
    parcel_context,
    restricted_docs,
)
from equity.matching import other_interest, parcel_crosswalk, payoff_links
from equity.matching.resolve import DEBT_KINDS, STOP
from equity.matching.review import WORDS
from equity.mortgage_search import (
    EQUITY_LABEL,
    POSSIBLE_VIEWS,
    address_macros,
    county_sql,
    unjoined_sql,
)

DEFAULT_DB = Path("data/search_index.duckdb")
STORAGE_VERSION = "v1.5.0"
# Part of every source's version: bump it when the index layout changes, so the next build
# re-indexes every source into the new layout.
INDEX_VERSION = "4"
LAKE = Path("data/lake")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id VARCHAR PRIMARY KEY, state VARCHAR, version VARCHAR NOT NULL,
    indexed_at TIMESTAMPTZ NOT NULL, rows VARCHAR);
-- Sources taken out because their folder is gone from the lake (drop_source). An export
-- without a source the last one had is refused unless the source is named here. states: whose
-- matcher rows went with it (comma-separated), loaded again if the source comes back.
CREATE TABLE IF NOT EXISTS dropped_sources (
    source_id VARCHAR PRIMARY KEY, dropped_at TIMESTAMPTZ NOT NULL, states VARCHAR);
CREATE TABLE IF NOT EXISTS names (
    source_id VARCHAR, party_id VARCHAR, raw_name VARCHAR, party_kind VARCHAR,
    org_form VARCHAR, name_key VARCHAR, jurisdiction VARCHAR, address_id VARCHAR,
    name_flag VARCHAR);
CREATE TABLE IF NOT EXISTS name_words (word VARCHAR, name_key VARCHAR, source_id VARCHAR);
CREATE TABLE IF NOT EXISTS word_sounds (word VARCHAR PRIMARY KEY, sound VARCHAR);
CREATE TABLE IF NOT EXISTS word_edits (del VARCHAR, word VARCHAR);
CREATE TABLE IF NOT EXISTS owners (
    source_id VARCHAR, party_id VARCHAR, parcel_uid VARCHAR, observed_on DATE);
CREATE TABLE IF NOT EXISTS owner_history (
    source_id VARCHAR, party_id VARCHAR, parcel_uid VARCHAR, observed_on DATE,
    superseded_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS parcels (
    source_id VARCHAR, parcel_uid VARCHAR, jurisdiction VARCHAR, parid_raw VARCHAR,
    situs_address_id VARCHAR, land_use_desc VARCHAR, zoning VARCHAR);
CREATE TABLE IF NOT EXISTS parcel_values (
    source_id VARCHAR, parcel_uid VARCHAR, tax_year INTEGER, appraised_total DOUBLE,
    assessed_value DOUBLE, homestead BOOLEAN);
CREATE TABLE IF NOT EXISTS parcel_acres (
    source_id VARCHAR, parcel_uid VARCHAR, acres DOUBLE);
CREATE TABLE IF NOT EXISTS value_history (
    source_id VARCHAR, parcel_uid VARCHAR, tax_year INTEGER, appraised_total DOUBLE,
    assessed_value DOUBLE, valid_from DATE);
CREATE TABLE IF NOT EXISTS addresses (
    address_id VARCHAR, line1 VARCHAR, city VARCHAR, state VARCHAR, zip5 VARCHAR,
    street_key VARCHAR);
CREATE TABLE IF NOT EXISTS instruments (
    source_id VARCHAR, instrument_uid VARCHAR, doc_type VARCHAR, doc_type_raw VARCHAR,
    recorded_on DATE, amount DOUBLE, consideration DOUBLE, executed_on DATE);
CREATE TABLE IF NOT EXISTS instrument_parcels (
    source_id VARCHAR, instrument_uid VARCHAR, parcel_uid VARCHAR, method VARCHAR);
CREATE TABLE IF NOT EXISTS instrument_refs (
    source_id VARCHAR, from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR);
-- What equity.matching.payoff_links says of each mortgage a payoff that cites nothing may pay
-- (config/payoff_links.yaml sources only). Only 'paid' closes a mortgage (its instrument_refs row).
CREATE TABLE IF NOT EXISTS payoff_links (
    source_id VARCHAR, mortgage_uid VARCHAR, status VARCHAR, release_uid VARCHAR,
    basis VARCHAR, candidates INTEGER, releases INTEGER, first_on DATE, last_on DATE);
-- Mortgages on lots their borrower does not own: a gas company's or pipeline's blanket loan on its
-- leases (equity.matching.other_interest, written by compact).
CREATE TABLE IF NOT EXISTS other_interest_lots (
    source_id VARCHAR, instrument_uid VARCHAR, parcel_uid VARCHAR, lots INTEGER,
    lots_with_holder INTEGER, lots_borrower_named INTEGER, other_holders INTEGER,
    holder_known BOOLEAN);
-- Recorder sources whose mortgages name parcels their county's roll numbers another way, so a
-- property with no mortgage here may have one (equity.mortgage_search, written by compact).
CREATE TABLE IF NOT EXISTS unjoined_recorders (
    source_id VARCHAR, fips VARCHAR, lots BIGINT, on_roll BIGINT);
CREATE TABLE IF NOT EXISTS instrument_parties (
    source_id VARCHAR, instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR);
CREATE TABLE IF NOT EXISTS cases (
    source_id VARCHAR, case_uid VARCHAR, court_id VARCHAR, case_number VARCHAR,
    case_type VARCHAR, nature_of_suit VARCHAR, filed_on DATE, closed_on DATE, status VARCHAR);
CREATE TABLE IF NOT EXISTS case_parties (
    source_id VARCHAR, case_uid VARCHAR, party_id VARCHAR, role VARCHAR);
CREATE TABLE IF NOT EXISTS judgments (
    source_id VARCHAR, case_uid VARCHAR, entered_on DATE, principal DOUBLE,
    judgment_type VARCHAR);
CREATE TABLE IF NOT EXISTS businesses (
    source_id VARCHAR, sos_id VARCHAR, name VARCHAR, name_key VARCHAR, org_form VARCHAR,
    status VARCHAR, formed_on DATE);
CREATE TABLE IF NOT EXISTS business_roles (
    source_id VARCHAR, sos_id VARCHAR, party_id VARCHAR, role VARCHAR, title VARCHAR);
-- The matcher's output per state (equity.matching.resolve, data/derived/<state>/). These core
-- columns are the ones search reads; a state's files may carry more (added on load).
CREATE TABLE IF NOT EXISTS matcher_runs (state VARCHAR PRIMARY KEY, version VARCHAR,
    indexed_at TIMESTAMPTZ, files VARCHAR);
CREATE TABLE IF NOT EXISTS m_matches (state VARCHAR, debtor_party_id VARCHAR,
    instrument_uid VARCHAR, owner_party_id VARCHAR, parcel_uid VARCHAR, rule_id VARCHAR,
    decision VARCHAR, key VARCHAR);
CREATE TABLE IF NOT EXISTS m_debtor_summary (state VARCHAR, debtor_party_id VARCHAR,
    debtor_name VARCHAR, liens BIGINT, open_amount DOUBLE, parcels BIGINT,
    parcel_value DOUBLE, has_auto BOOLEAN);
CREATE TABLE IF NOT EXISTS m_people (state VARCHAR, person_id VARCHAR, name VARCHAR,
    open_amount DOUBLE, parcels BIGINT, parcel_value DOUBLE);
CREATE TABLE IF NOT EXISTS m_person_of (state VARCHAR, party_id VARCHAR, person_id VARCHAR);
CREATE TABLE IF NOT EXISTS m_bankruptcy_flags (state VARCHAR, person_id VARCHAR,
    debtor_party_id VARCHAR, case_uid VARCHAR, court_id VARCHAR, chapter VARCHAR,
    status VARCHAR, decision VARCHAR);
CREATE TABLE IF NOT EXISTS m_transfer_flags (state VARCHAR);
CREATE TABLE IF NOT EXISTS m_mortgage_status (state VARCHAR);
-- equity.matching.gate (every reason not to act yet on a debtor, debt and parcel; an
-- unknown blocks) and equity.matching.deaths (the debtor's name on a death list).
CREATE TABLE IF NOT EXISTS m_action_gate (state VARCHAR, debtor_party_id VARCHAR,
    instrument_uid VARCHAR, parcel_uid VARCHAR, blocks VARCHAR[], eligible BOOLEAN,
    as_of DATE);
CREATE TABLE IF NOT EXISTS m_death_flags (state VARCHAR, debtor_party_id VARCHAR,
    death_date DATE, source_id VARCHAR, debt_after_death BOOLEAN);
-- equity.matching.holders: each claim's assignments of record (a recorded lien's
-- instrument_uid, or a court judgment's judgment_uid with its case_uid).
CREATE TABLE IF NOT EXISTS m_claim_assignment (state VARCHAR, uid VARCHAR, assigned_on DATE,
    basis VARCHAR, origin VARCHAR, from_uid VARCHAR, assignors VARCHAR[], assignees VARCHAR[],
    case_uid VARCHAR);
CREATE TABLE IF NOT EXISTS nicknames (word VARCHAR, alt VARCHAR);
-- Supplements: lake tables (or columns) the core tables leave out, loaded per source by
-- index_supplements under their own version, so adding one never re-indexes the core.
CREATE TABLE IF NOT EXISTS supplement_runs (source_id VARCHAR PRIMARY KEY, version VARCHAR,
    loaded_at TIMESTAMPTZ, counts VARCHAR);
CREATE TABLE IF NOT EXISTS business_addresses (source_id VARCHAR, sos_id VARCHAR,
    principal_address_id VARCHAR, mailing_address_id VARCHAR);
-- Registry roles with a valid_to: as the source prints it, or the last day a snapshot of a
-- registry listed a role its latest snapshot does not (equity.registry_history).
CREATE TABLE IF NOT EXISTS role_last_seen (source_id VARCHAR, sos_id VARCHAR, party_id VARCHAR,
    role VARCHAR, valid_to DATE);
CREATE TABLE IF NOT EXISTS assessment_ratios (source_id VARCHAR, geo_level VARCHAR,
    geo_id VARCHAR, geo_name VARCHAR, year INTEGER, property_class VARCHAR,
    ratio_kind VARCHAR, ratio_pct DOUBLE);
CREATE TABLE IF NOT EXISTS house_prices (source_id VARCHAR, geo_level VARCHAR,
    geo_id VARCHAR, year INTEGER, period INTEGER, index_value DOUBLE,
    annual_change_pct DOUBLE);
CREATE TABLE IF NOT EXISTS bankruptcies (source_id VARCHAR, case_uid VARCHAR,
    chapter VARCHAR, petition_on DATE, discharge_on DATE, dismissed_on DATE,
    converted_on DATE, asset_case BOOLEAN);
CREATE TABLE IF NOT EXISTS tax_delinquencies (source_id VARCHAR, parcel_uid VARCHAR,
    certificate_no VARCHAR, status_raw VARCHAR, times_listed INTEGER, observed_on DATE);
CREATE TABLE IF NOT EXISTS docket_entries (source_id VARCHAR, case_uid VARCHAR,
    entry_no INTEGER, entry_date DATE, text VARCHAR);
-- A bankruptcy case's dated events (bankruptcy_event): petition, dismissal, discharge,
-- conversion, closing, and stay relief, reopening, abandonment and lien avoidance where the
-- CM/ECF entry prints them (equity.adapters.federal.ecf_rss).
CREATE TABLE IF NOT EXISTS bankruptcy_events (source_id VARCHAR, case_uid VARCHAR,
    event VARCHAR, event_date DATE, chapter_to VARCHAR);
CREATE TABLE IF NOT EXISTS parcel_links (source_id VARCHAR, from_parcel_uid VARCHAR,
    to_parcel_uid VARCHAR, link_type VARCHAR, detail VARCHAR);
CREATE TABLE IF NOT EXISTS judgment_terms (source_id VARCHAR, case_uid VARCHAR,
    judgment_uid VARCHAR, principal DECIMAL(14,2), interest DECIMAL(14,2),
    costs DECIMAL(14,2), rate DECIMAL(9,6), lien_instrument_uid VARCHAR);
-- Every court judgment by its own uid (judgments has one row per judgment but no uid), and
-- every party a court source prints as owing one (judgment_obligor: role and liability as
-- printed, docs/definitions.md). A judgment's amount is on the judgment, counted once.
CREATE TABLE IF NOT EXISTS judgment_ids (source_id VARCHAR, case_uid VARCHAR,
    judgment_uid VARCHAR, entered_on DATE, principal DECIMAL(14,2), judgment_type VARCHAR);
-- A judgment's life as events as the source prints them (judgment_event, V0005): satisfied,
-- vacated, partial_satisfaction and the rest. court_judgments reads these to end a case the
-- source itself says is over (satisfaction_text 'judgment_event: ...'), not only its docket text.
CREATE TABLE IF NOT EXISTS judgment_events (source_id VARCHAR, judgment_uid VARCHAR,
    event VARCHAR, event_date DATE, amount DECIMAL(14,2));
CREATE TABLE IF NOT EXISTS judgment_obligors (source_id VARCHAR, judgment_uid VARCHAR,
    party_id VARCHAR, role VARCHAR, liability VARCHAR, liable_amount DECIMAL(14,2));
CREATE TABLE IF NOT EXISTS owner_types (source_id VARCHAR, party_id VARCHAR,
    parcel_uid VARCHAR, owner_type VARCHAR);
CREATE TABLE IF NOT EXISTS value_parts (source_id VARCHAR, parcel_uid VARCHAR,
    tax_year INTEGER, appraised_land DECIMAL(14,2), appraised_bldg DECIMAL(14,2),
    tax_class VARCHAR);
-- A sale price a source states per ownership period (ownership_period.sale_price: an assessor's
-- transfer history, such as WV ParcelWeb's), as given; rows with a price only.
CREATE TABLE IF NOT EXISTS ownership_sales (source_id VARCHAR, parcel_uid VARCHAR,
    party_id VARCHAR, valid_from DATE, sale_price DECIMAL(14,2), deed_book VARCHAR,
    deed_page VARCHAR);
-- Every value a source gives with its basis (value_estimate, V0025: assessed, appraised,
-- market_estimate, sale_price, broker_opinion), as given, never adjusted.
CREATE TABLE IF NOT EXISTS value_estimates (source_id VARCHAR, parcel_uid VARCHAR,
    basis VARCHAR, provider VARCHAR, as_of DATE, value DECIMAL(14,2));
-- What a recorded judgment's index entry says it is (judgment_lien_filing.judgment_class, V0064,
-- config/judgment_classes.yaml): state or federal money judgment, judgment lien, criminal case's
-- fines and costs, ..., or unclear. Only sources a rule set covers have rows.
CREATE TABLE IF NOT EXISTS judgment_classes (source_id VARCHAR, instrument_uid VARCHAR,
    judgment_class VARCHAR);
-- What a source publishes about one instrument beyond its columns (instrument_fact, V0029 and
-- V0048): a sale's qualified flag, validity code and parcel count, a PTAX-203 declaration's
-- outstanding mortgage and boxes, an administrative judgment's status. As the source gives it.
CREATE TABLE IF NOT EXISTS instrument_facts (source_id VARCHAR, instrument_uid VARCHAR,
    fact VARCHAR, value_num DECIMAL(14,2), value_text VARCHAR, source_field VARCHAR);
-- A parcel's tax-sale stages as a tax-sale list prints them (tax_sale_event, V0006; written by
-- equity.adapters.tax_sale_events): status_raw starts with the stage, record_key is the list's row.
CREATE TABLE IF NOT EXISTS tax_sale_events (source_id VARCHAR, parcel_uid VARCHAR,
    record_key VARCHAR, event VARCHAR, event_date DATE, tax_year INTEGER,
    amount DECIMAL(14,2), certificate_no VARCHAR, status_raw VARCHAR);
-- Documents a recorder source loaded with rows that name no parcel (data_issue no_parcel_id):
-- detail is the issue's JSON, with the address each row prints (equity.mortgage_search).
CREATE TABLE IF NOT EXISTS untied_documents (source_id VARCHAR, detail VARCHAR);
-- The legal descriptions of the recorders config/parcel_lots.yaml lists, and the properties each
-- of their mortgages with no parcel could be on by its lot (equity.legal_lots.store).
CREATE TABLE IF NOT EXISTS legal_texts (source_id VARCHAR, instrument_uid VARCHAR,
    legal_desc_raw VARCHAR);
CREATE TABLE IF NOT EXISTS mortgage_lots (source_id VARCHAR, instrument_uid VARCHAR,
    parcel_uid VARCHAR, how VARCHAR, fully_read BOOLEAN);
-- The bank, mortgage company or tax service a tax roll names for a parcel (V0061): what kind of
-- value it is, never a recorded mortgage.
CREATE TABLE IF NOT EXISTS lender_listings (source_id VARCHAR, parcel_uid VARCHAR,
    listed_as VARCHAR, code_name VARCHAR, listing_kind VARCHAR, tax_year INTEGER, observed_on DATE);
-- Forced sales a sale list prints (forced_sale, V0025: sheriff, tax deed and trustee sales),
-- as printed: the status, the scheduled and held dates, the parcel and the lien or judgment
-- enforced where the list names them (config/liens/ `forced_sale` or `surplus`).
CREATE TABLE IF NOT EXISTS forced_sales (source_id VARCHAR, sale_uid VARCHAR,
    sale_type VARCHAR, parcel_uid VARCHAR, case_uid VARCHAR, foreclosed_uid VARCHAR,
    status VARCHAR, scheduled_on DATE, held_on DATE, opening_bid DECIMAL(14,2),
    winning_bid DECIMAL(14,2), surplus_amount DECIMAL(14,2), record_key VARCHAR);
-- What each recorder's code table calls a DEED code (equity.chain_of_title.subtypes), refilled
-- from config/recorders/ by compact and pull: the chain's deed_subtype.
CREATE TABLE IF NOT EXISTS deed_subtypes (source_id VARCHAR, doc_type_raw VARCHAR,
    deed_subtype VARCHAR, label VARCHAR, config VARCHAR);
-- The types a county's recorder index prints for child-support and hospital / medical liens
-- (equity.restricted_docs) and those documents, refilled by compact and pull: nobody is found
-- through them. restricted_parties: the ids taken out with them, for the matcher's totals.
CREATE TABLE IF NOT EXISTS restricted_types (source_id VARCHAR, doc_type_raw VARCHAR);
CREATE TABLE IF NOT EXISTS restricted_documents (source_id VARCHAR, instrument_uid VARCHAR);
CREATE TABLE IF NOT EXISTS restricted_parties (source_id VARCHAR, party_id VARCHAR);
-- Parcel context (equity.parcel_context): each parcel's current point (parcel_geometry: lon,
-- lat in WGS84 and how the point was found), the number each listing of a listed source prints
-- (registration, licence or permit number; config/parcel_context.yaml), and, stored by
-- compact and pull, the property address of listings that name no parcel.
CREATE TABLE IF NOT EXISTS parcel_points (source_id VARCHAR, parcel_uid VARCHAR, lon DOUBLE,
    lat DOUBLE, location_method VARCHAR);
CREATE TABLE IF NOT EXISTS listing_numbers (source_id VARCHAR, instrument_uid VARCHAR,
    instrument_number VARCHAR);
CREATE TABLE IF NOT EXISTS listing_sites (source_id VARCHAR, instrument_uid VARCHAR,
    street_key VARCHAR, zip5 VARCHAR);
-- Rule outputs (written into the lake after a source's build, by rules): a recorded document
-- linked to its court case by the case number its recorder's index prints (instrument_case,
-- V0042, equity.case_links; source_id is the recorder source), and a court judgment's
-- satisfaction dates and renewals beside the documents recorded for it (rule_output rows of
-- rules court_land.*, equity.court_land; source_id is the court source, subject_id the
-- judgment_uid, result and citations the rule's JSON as written).
CREATE TABLE IF NOT EXISTS instrument_cases (source_id VARCHAR, row_id VARCHAR,
    rule_version VARCHAR, instrument_uid VARCHAR, recorded_on DATE, case_number_norm VARCHAR,
    case_uid VARCHAR, case_source_id VARCHAR, court_id VARCHAR, case_filed_on DATE);
CREATE TABLE IF NOT EXISTS court_land (source_id VARCHAR, row_id VARCHAR, rule_id VARCHAR,
    rule_version VARCHAR, subject_id VARCHAR, result VARCHAR, citations VARCHAR);
"""

# Every value the index holds for a parcel, one row per value with its basis (named after the
# column it came from) and year, as the source gives it: never adjusted by an index or a ratio
# (CLAUDE.md; the buyer's answers Q16). Per table the index may lack (an index built before
# the table existed): (table, SELECT ...). Columns: parcel_uid, source_id, basis, value, year
# (the tax year of a roll value, else the year of `dated`), year_of (tax_year, sale_date or
# as_of), dated (a sale's or estimate's date; NULL for roll values), provider (a
# value_estimate's provider), source_field (the lake column the value is). Totals of 0 or
# less are missing (value_or_null); land and improvement values as given, 0 included; a sale
# price only above 0. Deed prices (instrument.consideration) need the parcels per deed, so
# equity.search.show_parcel adds them (one-lot deeds) and this view does not.
VALUE_HISTORY_PARTS: tuple[tuple[str, str], ...] = (
    ("value_history", "SELECT parcel_uid, source_id, 'appraised' AS basis, "
                      "appraised_total::DOUBLE AS value, tax_year AS year, 'tax_year' AS year_of, "
                      "NULL::DATE AS dated, NULL::VARCHAR AS provider, "
                      "'parcel_assessment.appraised_total' AS source_field "
                      "FROM value_history WHERE appraised_total IS NOT NULL"),
    ("value_history", "SELECT parcel_uid, source_id, 'assessed', assessed_value::DOUBLE, "
                      "tax_year, 'tax_year', NULL, NULL, 'parcel_assessment.assessed_value' "
                      "FROM value_history WHERE assessed_value IS NOT NULL"),
    ("value_parts", "SELECT parcel_uid, source_id, 'appraised_land', appraised_land::DOUBLE, "
                    "tax_year, 'tax_year', NULL, NULL, 'parcel_assessment.appraised_land' "
                    "FROM value_parts WHERE appraised_land IS NOT NULL"),
    ("value_parts", "SELECT parcel_uid, source_id, 'appraised_improvement', "
                    "appraised_bldg::DOUBLE, tax_year, 'tax_year', NULL, NULL, "
                    "'parcel_assessment.appraised_bldg' "
                    "FROM value_parts WHERE appraised_bldg IS NOT NULL"),
    ("ownership_sales", "SELECT parcel_uid, source_id, 'sale_price', sale_price::DOUBLE, "
                        "year(valid_from), 'sale_date', valid_from, NULL, "
                        "'ownership_period.sale_price' FROM ownership_sales WHERE sale_price > 0"),
    ("value_estimates", "SELECT parcel_uid, source_id, basis, value::DOUBLE, year(as_of), "
                        "'as_of', as_of, provider, 'value_estimate.value' "
                        "FROM value_estimates WHERE value IS NOT NULL"),
)  # fmt: skip


def value_history_sql(have: Iterable[str] | None = None) -> str:
    """The union behind v_value_history, from the tables in `have` (all when None)."""
    tables = None if have is None else set(have)
    parts = [sql for t, sql in VALUE_HISTORY_PARTS if tables is None or t in tables]
    empty = ("SELECT NULL::VARCHAR AS parcel_uid, NULL::VARCHAR AS source_id, "
             "NULL::VARCHAR AS basis, NULL::DOUBLE AS value, NULL::INTEGER AS year, "
             "NULL::VARCHAR AS year_of, NULL::DATE AS dated, NULL::VARCHAR AS provider, "
             "NULL::VARCHAR AS source_field WHERE false")  # fmt: skip
    return " UNION ALL ".join(parts) if parts else empty


# Ready-made joins for SQL clients. Name-only links between sources are candidates, not
# matches: the matcher (equity.matching.resolve) decides links with address and ZIP rules.
VIEWS = """
CREATE OR REPLACE VIEW v_party AS
SELECT n.source_id, n.party_id, n.source_id || ':' || n.party_id AS ref, n.raw_name,
       n.party_kind, n.name_key, s.state, a.line1, a.city, a.state AS addr_state, a.zip5
FROM names n JOIN sources s USING (source_id) LEFT JOIN addresses a USING (address_id);
CREATE OR REPLACE VIEW v_owner_parcels AS
SELECT o.source_id, o.party_id, o.source_id || ':' || o.party_id AS ref, n.raw_name,
       o.parcel_uid, o.observed_on, v.tax_year, v.appraised_total, v.assessed_value,
       v.homestead, p.land_use_desc, a.line1 AS situs_line1, a.city AS situs_city,
       a.zip5 AS situs_zip
FROM owners o JOIN names n USING (source_id, party_id)
LEFT JOIN parcels p USING (source_id, parcel_uid)
LEFT JOIN parcel_values v USING (source_id, parcel_uid)
LEFT JOIN addresses a ON a.address_id = p.situs_address_id;
CREATE OR REPLACE VIEW v_party_documents AS
SELECT ip.source_id, ip.party_id, ip.source_id || ':' || ip.party_id AS ref, n.raw_name,
       ip.role, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on, i.amount
FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
JOIN names n USING (source_id, party_id);
CREATE OR REPLACE VIEW v_party_cases AS
SELECT cp.source_id, cp.party_id, cp.source_id || ':' || cp.party_id AS ref, n.raw_name,
       cp.role, c.court_id, c.case_number, c.nature_of_suit, c.filed_on, c.closed_on,
       j.entered_on AS judgment_on, j.principal AS judgment_principal
FROM case_parties cp JOIN cases c USING (source_id, case_uid)
JOIN names n USING (source_id, party_id) LEFT JOIN judgments j USING (source_id, case_uid);
-- Each party a court judgment is owed by (judgment_obligors), with its role and liability as
-- the source prints them, the judgment's case, date and amount, and the case's creditors
-- (role creditor, else plaintiff). Filter on party_id, name_key or case_uid.
CREATE OR REPLACE VIEW v_judgment_obligors AS
SELECT o.source_id, o.judgment_uid, j.case_uid, o.party_id,
       o.source_id || ':' || o.party_id AS ref, n.raw_name, n.name_key, o.role, o.liability,
       o.liable_amount, j.entered_on, j.principal, j.judgment_type,
       (SELECT count(DISTINCT x.party_id) FROM judgment_obligors x
         WHERE x.source_id = o.source_id AND x.judgment_uid = o.judgment_uid) AS obligors
FROM judgment_obligors o
LEFT JOIN judgment_ids j ON j.source_id = o.source_id AND j.judgment_uid = o.judgment_uid
LEFT JOIN names n ON n.source_id = o.source_id AND n.party_id = o.party_id;
-- Each recorded document tied to a court case, and how: 'instrument_case' (the case number
-- its recorder's index prints equals the case's, rule case_link.exact_case_number) or
-- 'judgment.lien_instrument_uid' (the court source names the document as its judgment's lien
-- instrument). link_ref cites the row. A document with no row is not shown to have no case.
CREATE OR REPLACE VIEW v_instrument_case AS
SELECT ic.source_id AS instrument_source_id, ic.instrument_uid, ic.recorded_on,
       ic.case_source_id, ic.case_uid, ic.case_source_id || ':' || ic.case_uid AS case_ref,
       ic.court_id, ic.case_number_norm AS case_number, 'instrument_case' AS link,
       'instrument_case:' || ic.row_id AS link_ref
FROM instrument_cases ic
UNION ALL
SELECT NULL, t.lien_instrument_uid, NULL, t.source_id, t.case_uid,
       t.source_id || ':' || t.case_uid, c.court_id, c.case_number,
       'judgment.lien_instrument_uid', 'judgment:' || t.source_id || ':' || t.judgment_uid
FROM judgment_terms t
LEFT JOIN (SELECT source_id, case_uid, any_value(court_id) AS court_id,
                  any_value(case_number) AS case_number FROM cases GROUP BY ALL) c
  ON c.source_id = t.source_id AND c.case_uid = t.case_uid
WHERE t.lien_instrument_uid IS NOT NULL;
-- The court_land rule rows (equity.court_land) with the judgment's case: rule_id
-- court_land.satisfaction_dates, court_land.renewal_dates or court_land.renewal_pair; result
-- is the rule's JSON (docs/definitions.md). Filter on case_ref or judgment_uid.
CREATE OR REPLACE VIEW v_court_land AS
SELECT l.source_id, l.subject_id AS judgment_uid, j.case_uid,
       l.source_id || ':' || j.case_uid AS case_ref, l.rule_id, l.rule_version, l.result,
       l.citations, l.row_id
FROM court_land l
LEFT JOIN judgment_ids j ON j.source_id = l.source_id AND j.judgment_uid = l.subject_id;
-- Several judgments of one creditor against one debtor, by name key (a saved search, not a
-- conclusion: same name key is a lead, not proof of one person or one creditor). One row per
-- (debtor name key, creditor name key, state): each court judgment counted once however many
-- of its obligors or creditors share the keys. The debtors are a judgment's obligors
-- (judgment_obligors), else, for a source that writes none, its case's debtor parties, or its
-- defendants when the case names no debtor or creditor and the judgment's type runs against
-- them (default, money, deficiency, consent: the matcher's rule); the creditors are the case's
-- creditor parties, else its plaintiffs. total_amount sums the judgments that state an
-- amount; two judgments of one case (e.g. a judgment and its amended judgment) can be one
-- debt, so judgments lists each with its case to read. Filter on debtor_key or
-- creditor_key, and judgment_count >= 2 for repeats.
CREATE OR REPLACE VIEW v_creditor_debtor_judgments AS
WITH jd AS (
    SELECT source_id, case_uid, judgment_uid, entered_on, principal, judgment_type
    FROM judgment_ids
), has_obl AS (
    SELECT DISTINCT source_id, judgment_uid FROM judgment_obligors
), case_roles AS (
    SELECT source_id, case_uid, bool_or(role IN ('debtor', 'creditor')) AS named
    FROM case_parties GROUP BY ALL
), deb AS (
    SELECT o.source_id, o.judgment_uid, o.party_id FROM judgment_obligors o
    UNION
    SELECT jd.source_id, jd.judgment_uid, cp.party_id
    FROM jd JOIN case_parties cp USING (source_id, case_uid)
    JOIN case_roles cr USING (source_id, case_uid)
    WHERE NOT EXISTS (SELECT 1 FROM has_obl h WHERE h.source_id = jd.source_id
                      AND h.judgment_uid = jd.judgment_uid)
      AND (cp.role = 'debtor'
           OR (cp.role = 'defendant' AND NOT cr.named
               AND jd.judgment_type IN ('default', 'money', 'deficiency', 'consent')))
), cred AS (
    SELECT cp.source_id, cp.case_uid, cp.party_id FROM case_parties cp
    JOIN case_roles cr USING (source_id, case_uid)
    WHERE cp.role = 'creditor' OR (cp.role = 'plaintiff' AND NOT cr.named)
), pairs AS (
    SELECT DISTINCT dn.name_key AS debtor_key, cn.name_key AS creditor_key, s.state,
           jd.source_id, jd.judgment_uid, jd.case_uid, jd.entered_on, jd.principal
    FROM jd JOIN deb d USING (source_id, judgment_uid)
    JOIN cred c ON c.source_id = jd.source_id AND c.case_uid = jd.case_uid
    JOIN names dn ON dn.source_id = d.source_id AND dn.party_id = d.party_id
    JOIN names cn ON cn.source_id = c.source_id AND cn.party_id = c.party_id
    JOIN sources s ON s.source_id = jd.source_id
    WHERE dn.name_key <> '' AND cn.name_key <> ''
)
SELECT debtor_key, creditor_key, state, count(*) AS judgment_count,
       count(DISTINCT source_id || ':' || case_uid) AS case_count,
       sum(principal) AS total_amount,
       count(*) FILTER (WHERE principal IS NULL) AS judgments_without_amount,
       min(entered_on) AS first_entered, max(entered_on) AS last_entered,
       list({'judgment_ref': source_id || ':' || judgment_uid,
             'case_ref': source_id || ':' || case_uid, 'entered_on': entered_on,
             'amount': principal} ORDER BY entered_on, judgment_uid) AS judgments
FROM pairs GROUP BY debtor_key, creditor_key, state;
-- One row per name and state: a name on a debt (lien, judgment, lis pendens...) that also
-- owns parcels in the same state, with the debts and parcels behind it. Each side is
-- aggregated before the join, so a common name cannot multiply rows. Name-only: these are
-- leads to check against address and ZIP, not matches.
CREATE OR REPLACE VIEW v_debtor_owner_candidates AS
WITH dr AS (  -- debtor-side parties on debt documents: one row per party and document
    SELECT DISTINCT n.name_key, s.state, n.raw_name, ip.source_id, ip.party_id,
           i.instrument_uid, i.amount, i.recorded_on, i.doc_type
    FROM instrument_parties ip
    JOIN instruments i USING (source_id, instrument_uid)
    JOIN names n USING (source_id, party_id)
    JOIN sources s USING (source_id)
    WHERE i.doc_type IN ('JUDGMENT_LIEN', 'ABSTRACT_OF_JUDGMENT', 'EXECUTION', 'LIS_PENDENS',
                         'MECHANICS_LIEN', 'STATUTORY_LIEN', 'TAX_LIEN_STATE',
                         'TAX_LIEN_FEDERAL', 'COURT_ORDER')
      AND ip.role IN ('debtor', 'borrower', 'grantor')  -- the party that owes, not the creditor
      AND len(string_split(n.name_key, ' ')) >= 2 AND n.name_flag IS NULL
      AND ip.source_id NOT IN (SELECT source_id FROM restricted_sources)
), inst AS (  -- each document once, however many same-name parties it lists
    SELECT name_key, state, source_id, instrument_uid, any_value(amount) AS amount,
           any_value(recorded_on) AS recorded_on, any_value(doc_type) AS doc_type
    FROM dr GROUP BY name_key, state, source_id, instrument_uid
), debt AS (
    SELECT name_key, state, count(*) AS debts, sum(amount) AS debt_amount,
           min(recorded_on) AS first_debt_on, max(recorded_on) AS last_debt_on,
           list(DISTINCT doc_type ORDER BY doc_type) AS doc_types
    FROM inst GROUP BY name_key, state
), dnames AS (
    SELECT name_key, state, any_value(raw_name) AS debtor_name,
           list(DISTINCT source_id || ':' || party_id ORDER BY source_id || ':' || party_id
                )[1:20] AS debtor_refs
    FROM dr GROUP BY name_key, state
), mm AS (  -- the matcher's auto links, aggregated apart so they cannot multiply debts
    SELECT p.name_key, p.state, count(DISTINCT m.debtor_party_id) AS matcher_auto_debtors,
           list(DISTINCT m.rule_id) AS matcher_rules
    FROM (SELECT DISTINCT name_key, state, party_id FROM dr) p
    JOIN m_matches m ON m.debtor_party_id = p.party_id AND m.decision = 'auto'
    GROUP BY p.name_key, p.state
), op AS (  -- owner records of the same name in the same state, and their parcels
    SELECT DISTINCT n.name_key, s.state, o.source_id, o.party_id, o.parcel_uid
    FROM dnames d
    JOIN names n ON n.name_key = d.name_key
    JOIN sources s ON s.source_id = n.source_id AND s.state = d.state
    JOIN owners o ON o.source_id = n.source_id AND o.party_id = n.party_id
    WHERE n.name_flag IS NULL
), pval AS (  -- one value per parcel, however many sources list it
    SELECT parcel_uid, max(coalesce(appraised_total, assessed_value)) AS value
    FROM parcel_values WHERE parcel_uid IN (SELECT parcel_uid FROM op) GROUP BY parcel_uid
), worth AS (  -- joined, not looked up per name: New York took over 10 minutes, now 1
    SELECT x.name_key, x.state, sum(pv.value) AS parcel_value
    FROM (SELECT DISTINCT name_key, state, parcel_uid FROM op) x JOIN pval pv USING (parcel_uid)
    GROUP BY x.name_key, x.state
), own AS (
    SELECT op.name_key, op.state, count(DISTINCT op.parcel_uid) AS parcels,
           any_value(w.parcel_value) AS parcel_value,
           list(DISTINCT op.parcel_uid ORDER BY op.parcel_uid)[1:20] AS parcel_uids,
           list(DISTINCT op.source_id || ':' || op.party_id
                ORDER BY op.source_id || ':' || op.party_id)[1:20] AS owner_refs
    FROM op LEFT JOIN worth w ON w.name_key = op.name_key AND w.state = op.state
    GROUP BY op.name_key, op.state
)
SELECT d.state, n.debtor_name, d.name_key, d.debts, d.debt_amount, d.doc_types,
       d.first_debt_on, d.last_debt_on, o.parcels, o.parcel_value, n.debtor_refs,
       o.owner_refs, o.parcel_uids, coalesce(mm.matcher_auto_debtors, 0) AS matcher_auto_debtors,
       coalesce(mm.matcher_rules, []) AS matcher_rules
FROM debt d JOIN dnames n USING (name_key, state) JOIN own o USING (name_key, state)
LEFT JOIN mm USING (name_key, state);
-- Net equity per parcel where recorder data exists: the latest value minus mortgages and
-- deeds of trust recorded against the parcel that no recorded release points at. Only
-- counties where a recorded mortgage is tied to a parcel get a row: elsewhere senior debt is
-- unknown, not zero. mortgage_search says how well the county was searched (the rule is in
-- equity.mortgage_search): `partly_searched` leaves equity_est NULL, and equity_partial_est
-- holds the value less the mortgages that were found. Delinquent property tax is its own column
-- (tax_delinquency_listings: the parcel's listings in tax_delinquencies), never netted: the
-- listings print no amount. mortgage_check answers for the one property (equity.mortgage_search
-- "One property at a time"): searched, possible_mortgage (counted by possible_by_address,
-- possible_by_lot and possible_by_owner, listed in v_possible_mortgages) or unknown;
-- mortgages_anywhere counts the county's mortgages that could be on any property. It never
-- changes equity_est.
-- equity_checked_est is the value of a property that reads `searched` in a partly searched county
-- and has no mortgage on record, never without equity_label (an estimate, and why).
CREATE OR REPLACE VIEW v_parcel_equity AS
SELECT *, CASE WHEN mortgage_search = 'partly_searched' AND mortgage_check = 'searched'
               AND mortgages = 0 AND other_interest_owner_known IS NOT false
               THEN value END AS equity_checked_est,
       CASE WHEN equity_checked_est IS NOT NULL THEN '@EQUITY_LABEL@' END AS equity_label
FROM (
WITH covered AS (
    FROM v_mortgage_search
), mort AS (
    SELECT DISTINCT x.parcel_uid, i.source_id, i.instrument_uid, i.amount, i.recorded_on
    FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
    ANTI JOIN other_interest_lots o ON o.parcel_uid = x.parcel_uid
      AND o.source_id = x.source_id AND o.instrument_uid = x.instrument_uid
    WHERE i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
), released AS (
    SELECT DISTINCT source_id, to_uid FROM instrument_refs
    WHERE ref_type IN ('releases', 'satisfies_judgment')
), open AS (
    SELECT m.* FROM mort m
    ANTI JOIN released r ON r.source_id = m.source_id AND r.to_uid = m.instrument_uid
), val AS (
    SELECT parcel_uid, max(coalesce(appraised_total, assessed_value)) AS value,
           max(tax_year) AS tax_year
    FROM parcel_values GROUP BY parcel_uid
), mstat AS (
    SELECT m.parcel_uid, count(*) AS mortgages,
           count(*) FILTER (WHERE o.instrument_uid IS NOT NULL) AS open_mortgages,
           sum(o.amount) AS open_principal,
           count(*) FILTER (WHERE o.instrument_uid IS NOT NULL AND o.amount IS NULL)
             AS open_without_amount,
           min(o.recorded_on) AS oldest_open_on,
           count(*) FILTER (WHERE o.instrument_uid IS NOT NULL AND p.mortgage_uid IS NOT NULL)
             AS maybe_paid
    FROM mort m LEFT JOIN open o USING (parcel_uid, source_id, instrument_uid)
    LEFT JOIN payoff_links p
      ON p.source_id = m.source_id AND p.mortgage_uid = m.instrument_uid
    GROUP BY m.parcel_uid
), other AS (
    SELECT parcel_uid, count(*) AS loans, bool_and(holder_known) AS holder_known
    FROM other_interest_lots o ANTI JOIN released r
      ON r.source_id = o.source_id AND r.to_uid = o.instrument_uid
    GROUP BY parcel_uid
), dtax AS (
    SELECT parcel_uid, count(DISTINCT (source_id, certificate_no)) AS listings
    FROM tax_delinquencies GROUP BY parcel_uid
), poss AS (
    FROM v_possible_counts
), known AS (
    SELECT DISTINCT parcel_uid FROM v_parcel_known_names
    WHERE parcel_uid IN (SELECT parcel_uid FROM v_parcel_addresses)
)
SELECT v.parcel_uid, v.value, v.tax_year, coalesce(s.mortgages, 0) AS mortgages,
       coalesce(s.open_mortgages, 0) AS open_mortgages, coalesce(s.open_principal, 0)
         AS open_principal, s.oldest_open_on,
       CASE WHEN coalesce(s.open_without_amount, 0) = 0 AND c.status = 'searched'
                 AND coalesce(h.holder_known, true)
            THEN v.value - coalesce(s.open_principal, 0) END AS equity_est,
       coalesce(s.open_without_amount, 0) > 0 AS principal_unknown,
       coalesce(t.listings, 0) AS tax_delinquency_listings,
       c.status AS mortgage_search,
       CASE WHEN coalesce(s.open_without_amount, 0) = 0 AND c.status = 'partly_searched'
                 AND coalesce(h.holder_known, true)
            THEN v.value - coalesce(s.open_principal, 0) END AS equity_partial_est,
       CASE WHEN q.parcel_uid IS NOT NULL THEN 'possible_mortgage'
            WHEN w.placeable AND k.parcel_uid IS NOT NULL
                 AND c.fips NOT IN (SELECT fips FROM unjoined_recorders) THEN 'searched'
            ELSE 'unknown' END AS mortgage_check,
       coalesce(q.by_address, 0) AS possible_by_address,
       coalesce(q.by_owner, 0) AS possible_by_owner,
       coalesce(q.by_lot, 0) AS possible_by_lot, w.anywhere AS mortgages_anywhere,
       coalesce(s.maybe_paid, 0) AS open_mortgages_maybe_paid,
       coalesce(h.loans, 0) AS other_interest_loans,
       h.holder_known AS other_interest_owner_known
FROM val v JOIN covered c ON c.fips = left(v.parcel_uid, 5)
JOIN v_mortgage_places w USING (fips)
LEFT JOIN poss q USING (parcel_uid) LEFT JOIN known k USING (parcel_uid)
LEFT JOIN mstat s USING (parcel_uid) LEFT JOIN dtax t USING (parcel_uid)
LEFT JOIN other h USING (parcel_uid));
-- Facts per parcel that anyone applying the written definition to the index gets
-- (docs/definitions.md, "Parcel facts"). No row decides anything: a screen ("absentee owners
-- who bought before 2010") is a saved search over these columns.
--   owner_mailing_is_situs   yes when an owner's address (owner of record in any source) has the
--                            same street key and ZIP as one of the parcel's situs addresses; no
--                            when owner addresses and a situs are known and none is the same;
--                            NULL when either is missing
--   owner_mailing_in_state   yes when an owner's address is in the parcel source's state; no
--                            when owner addresses with a state are known and none is; else NULL
--   deeds_loaded             DEED documents tied to the parcel in the index (the sources loaded,
--                            not every deed ever recorded)
--   last_deed_on             the latest recording date of those deeds
CREATE OR REPLACE VIEW v_parcel_facts AS
WITH base AS (
    SELECT p.parcel_uid, first(s.state ORDER BY p.source_id) AS state
    FROM parcels p JOIN sources s USING (source_id) GROUP BY p.parcel_uid
), situs AS (
    SELECT DISTINCT p.parcel_uid, a.street_key, a.zip5
    FROM parcels p JOIN addresses a ON a.address_id = p.situs_address_id
    WHERE a.street_key IS NOT NULL AND a.zip5 IS NOT NULL
), mail AS (
    SELECT DISTINCT o.parcel_uid, a.street_key, a.zip5, a.state
    FROM owners o JOIN names n USING (source_id, party_id)
    JOIN addresses a ON a.address_id = n.address_id
), at_situs AS (
    SELECT m.parcel_uid, bool_or(s.parcel_uid IS NOT NULL) AS same
    FROM mail m LEFT JOIN situs s
      ON s.parcel_uid = m.parcel_uid AND s.street_key = m.street_key AND s.zip5 = m.zip5
    WHERE m.street_key IS NOT NULL AND m.zip5 IS NOT NULL
    GROUP BY m.parcel_uid
), in_state AS (
    SELECT m.parcel_uid, bool_or(m.state = b.state) AS same
    FROM mail m JOIN base b USING (parcel_uid)
    WHERE m.state IS NOT NULL AND b.state IS NOT NULL
    GROUP BY m.parcel_uid
), deeds AS (
    SELECT x.parcel_uid, count(DISTINCT (i.source_id, i.instrument_uid)) AS deeds_loaded,
           max(i.recorded_on) AS last_deed_on
    FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
    WHERE i.doc_type = 'DEED'
    GROUP BY x.parcel_uid
)
SELECT b.parcel_uid,
       CASE WHEN b.parcel_uid IN (SELECT parcel_uid FROM situs) THEN a.same END
         AS owner_mailing_is_situs,
       st.same AS owner_mailing_in_state,
       coalesce(d.deeds_loaded, 0) AS deeds_loaded, d.last_deed_on
FROM base b LEFT JOIN at_situs a USING (parcel_uid) LEFT JOIN in_state st USING (parcel_uid)
LEFT JOIN deeds d USING (parcel_uid);
"""
# Every value of a parcel by basis, source and year (VALUE_HISTORY_PARTS; docs/definitions.md
# "Value history"). Filter on parcel_uid.
VIEWS = (
    "CREATE OR REPLACE VIEW v_mortgage_search AS "
    + county_sql(
        "instruments", "instrument_parcels", "source_id, instrument_uid", "unjoined_recorders"
    )
    + ";\n"
    + POSSIBLE_VIEWS
    + VIEWS.replace("@EQUITY_LABEL@", EQUITY_LABEL)
)
VIEWS += f"CREATE OR REPLACE VIEW v_value_history AS {value_history_sql()};\n"

# Catalog table -> (lake table, {catalog column: SQL over the lake row}, current): current=True
# keeps rows not superseded, False keeps only superseded ones (history).
# Columns a source's Parquet lacks (older builds) become NULL.
INDEXED: dict[str, tuple[str, dict[str, str], bool]] = {
    "names": (
        "party",
        {
            "source_id": "source_id",
            "party_id": "party_id",
            "raw_name": "raw_name",
            "party_kind": "party_kind",
            "org_form": "org_form",
            "name_key": "name_key(raw_name)",
            "jurisdiction": "jurisdiction",
            "address_id": "address_id",
            "name_flag": "name_flag(raw_name)",
        },
        True,
    ),
    "owner_history": (
        "owner_snapshot",
        {
            "source_id": "source_id",
            "party_id": "party_id",
            "parcel_uid": "parcel_uid",
            "observed_on": "observed_on",
            "superseded_at": "superseded_at",
        },
        False,  # superseded rows only: who the snapshots used to list
    ),
    "value_history": (
        "parcel_assessment",
        {
            "source_id": "source_id",
            "parcel_uid": "parcel_uid",
            "tax_year": "tax_year",
            "appraised_total": "value_or_null(appraised_total)",
            "assessed_value": "value_or_null(assessed_value)",
            "valid_from": "valid_from",
        },
        True,
    ),
    "instrument_refs": (
        "instrument_ref",
        {
            "source_id": "source_id",
            "from_uid": "from_uid",
            "to_uid": "to_uid",
            "ref_type": "ref_type",
        },
        True,
    ),
    "owners": (
        "owner_snapshot",
        {
            "source_id": "source_id",
            "party_id": "party_id",
            "parcel_uid": "parcel_uid",
            "observed_on": "observed_on",
        },
        True,
    ),
    "parcels": (
        "parcel",
        {
            "source_id": "source_id",
            "parcel_uid": "parcel_uid",
            "jurisdiction": "jurisdiction",
            "parid_raw": "parid_raw",
            "situs_address_id": "situs_address_id",
            "land_use_desc": "coalesce(land_use_desc, land_use_code)",
            "zoning": "zoning",
        },
        True,
    ),
    "parcel_acres": (
        "parcel_geometry",
        {"source_id": "source_id", "parcel_uid": "parcel_uid", "acres": "acres"},
        True,
    ),
    "instruments": (
        "instrument",
        {
            "source_id": "source_id",
            "instrument_uid": "instrument_uid",
            "doc_type": "doc_type",
            "doc_type_raw": "doc_type_raw",
            "recorded_on": "recorded_on",
            "amount": "coalesce(principal_amount, max_secured_amount)",
            "consideration": "consideration",
            "executed_on": "executed_on",
        },
        True,
    ),
    "instrument_parcels": (
        "instrument_parcel",
        {
            "source_id": "source_id",
            "instrument_uid": "instrument_uid",
            "parcel_uid": "parcel_uid",
            "method": "method",
        },
        True,
    ),
    "instrument_parties": (
        "instrument_party",
        {
            "source_id": "source_id",
            "instrument_uid": "instrument_uid",
            "party_id": "party_id",
            "role": "role",
        },
        True,
    ),
    "cases": (
        "court_case",
        {
            "source_id": "source_id",
            "case_uid": "case_uid",
            "court_id": "court_id",
            "case_number": "case_number_raw",
            "case_type": "case_type",
            "nature_of_suit": "nature_of_suit",
            "filed_on": "filed_on",
            "closed_on": "closed_on",
            "status": "status",
        },
        True,
    ),
    "case_parties": (
        "case_party",
        {"source_id": "source_id", "case_uid": "case_uid", "party_id": "party_id", "role": "role"},
        True,
    ),
    "judgments": (
        "judgment",
        {
            "source_id": "source_id",
            "case_uid": "case_uid",
            "entered_on": "entered_on",
            "principal": "principal",
            "judgment_type": "judgment_type",
        },
        True,
    ),
    "businesses": (
        "business",
        {
            "source_id": "source_id",
            "sos_id": "sos_id",
            "name": "name",
            "name_key": "name_key(name)",
            "org_form": "org_form",
            "status": "status",
            "formed_on": "formed_on",
        },
        True,
    ),
    "business_roles": (
        "business_role",
        {
            "source_id": "source_id",
            "sos_id": "sos_id",
            "party_id": "party_id",
            "role": "role",
            "title": "title",
        },
        True,
    ),
}
PER_SOURCE = (*INDEXED, "name_words", "parcel_values")
# compact() sorts each lookup table by the key search filters on, so DuckDB's per-row-group
# min/max (zone maps) skips nearly every block for a short list of keys.
SORT_KEYS = (("names", "name_key"), ("name_words", "word"), ("owners", "party_id"),
             ("instrument_parties", "party_id"), ("case_parties", "party_id"),
             ("business_roles", "party_id"), ("businesses", "name_key"),
             ("parcels", "parcel_uid"), ("parcel_values", "parcel_uid"),
             ("parcel_acres", "parcel_uid"), ("instruments", "instrument_uid"),
    ("instrument_parcels", "parcel_uid"),
    ("instrument_refs", "to_uid"),
    ("owner_history", "parcel_uid"),
    ("value_history", "parcel_uid"), ("cases", "case_uid"),
             ("judgments", "case_uid"), ("addresses", "address_id"),
             ("value_parts", "parcel_uid"), ("owner_types", "party_id"),
             ("docket_entries", "case_uid"), ("bankruptcies", "case_uid"),
             ("tax_delinquencies", "parcel_uid"), ("parcel_links", "from_parcel_uid"),
             ("judgment_terms", "case_uid"), ("house_prices", "geo_id"),
             ("assessment_ratios", "geo_id"), ("business_addresses", "sos_id"),
             ("instrument_facts", "instrument_uid"), ("judgment_classes", "instrument_uid"),
             ("bankruptcy_events", "case_uid"), ("lender_listings", "parcel_uid"),
             ("tax_sale_events", "parcel_uid"), ("forced_sales", "parcel_uid"),
             ("ownership_sales", "parcel_uid"),
             ("value_estimates", "parcel_uid"), ("parcel_points", "parcel_uid"),
             ("listing_numbers", "instrument_uid"), ("role_last_seen", "sos_id"),
             ("judgment_ids", "case_uid"), ("judgment_obligors", "party_id"),
             ("instrument_cases", "instrument_uid"), ("court_land", "subject_id"))  # fmt: skip
LAKE_TABLES = ("party", "owner_snapshot", "parcel", "parcel_assessment", "address", "instrument",
               "instrument_party",
    "instrument_parcel",
    "instrument_ref", "court_case", "case_party", "judgment", "business",
               "business_role")  # fmt: skip


# Legal-form words org_key drops (with STOP), so a registry name and a deed party compare.
ORG_FORMS = ("LLC", "L", "C", "INC", "CORP", "CORPORATION", "INCORPORATED", "CO", "COMPANY",
             "LTD", "LIMITED", "LP", "LLP", "PLLC", "PC", "PA", "LC", "THE")  # fmt: skip
COMPANY_FORMS = Path(__file__).parent / "data" / "company_forms.yml"
# How a word's first letters sound: (spelling, sound), longest spelling first. C becomes K
# only before A, O, U or a consonant other than H (CE/CI/CY sound S; CH is its own sound).
INITIAL_SOUNDS = (("CHR", "KR"), ("PH", "F"), ("WR", "R"), ("KN", "N"), ("GN", "N"),
                  ("PN", "N"), ("PS", "S"), ("WH", "W"), ("Q", "K"), ("X", "Z"))  # fmt: skip
PHON_SQL = "\n            ".join(
    [f"WHEN starts_with(ph_w, '{a}') THEN '{b}' || ph_w[{len(a) + 1}:]" for a, b in INITIAL_SOUNDS]
    + ["WHEN regexp_matches(ph_w, '^C[^EIYH]') THEN 'K' || ph_w[2:]"]
)


def _org_form_words(text: str) -> str:
    """A form as org_key sees it: upper case, periods and apostrophes dropped, other
    punctuation a space."""
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", re.sub(r"[.']", "", text.upper())).split())


def company_forms(path: Path = COMPANY_FORMS) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(single-word forms, multi-word forms longest first) from company_forms.yml (the
    English legal forms of fingerprints' company-type table, MIT: data/README.md)."""
    data = yaml.safe_load(path.read_text())
    forms = {_org_form_words(f) for t in data["types"] for f in [t["main"], *t["forms"]]}
    forms.discard("")
    words = tuple(sorted({f for f in forms if " " not in f} | set(ORG_FORMS)))
    phrases = tuple(sorted((f for f in forms if " " in f), key=lambda f: (-len(f), f)))
    return words, phrases


# Restricted debt kinds (docs/definitions.md): privacy categories such as child support or
# medical debt. Their records show on a parcel's own lien list only, never in a search across
# people: name search, --show, leads and candidates, network, same-name and household
# expansion, the watchlist. Read from config at query time, so a change applies without a
# rebuild; EQUITY_DEBT_KINDS points tests at another file.
_RESTRICTED: dict[tuple[str, float], frozenset[str]] = {}


def restricted_sources(path: Path | None = None) -> frozenset[str]:
    """Source ids whose debt kind is in debt_kinds.yaml's restricted_kinds."""
    p = path or Path(os.environ.get("EQUITY_DEBT_KINDS") or DEBT_KINDS)
    try:
        key = (str(p), p.stat().st_mtime)
    except FileNotFoundError:
        return frozenset()
    if key not in _RESTRICTED:
        data = yaml.safe_load(p.read_text()) or {}
        kinds = {str(k) for k in data.get("restricted_kinds") or []}
        _RESTRICTED.clear()
        _RESTRICTED[key] = frozenset(
            str(s) for s, k in (data.get("sources") or {}).items() if str(k) in kinds
        )
    return _RESTRICTED[key]


def not_restricted(col: str) -> str:
    """An SQL condition ("AND col NOT IN (...)") keeping restricted sources out, or ""."""
    rs = restricted_sources()
    if not rs:
        return ""
    quoted = ", ".join("'" + s.replace("'", "''") + "'" for s in sorted(rs))
    return f" AND {col} NOT IN ({quoted})"


def not_restricted_refs(col: str) -> str:
    """not_restricted for a list of source_id:party_id refs (leads.debtor_refs): keeps a
    row built before a kind was restricted out of results until the next build drops it."""
    rs = restricted_sources()
    if not rs:
        return ""
    quoted = ", ".join("'" + s.replace("'", "''") + "'" for s in sorted(rs))
    sources = f"list_transform({col}, lambda r: split_part(r, ':', 1))"
    return f" AND NOT list_has_any({sources}, [{quoted}])"


def restricted_ref(ref: str) -> bool:
    """Whether a source_id:party_id ref (or a bare source_id) is from a restricted source."""
    return ref.partition(":")[0] in restricted_sources()


def sync_restricted(con: duckdb.DuckDBPyConnection) -> None:
    """Store the restricted source ids in the index (restricted_sources), so the candidates
    view, and the leads built from it, leave them out."""
    con.execute("CREATE OR REPLACE TABLE restricted_sources (source_id VARCHAR)")
    rs = sorted(restricted_sources())
    if rs:
        con.executemany("INSERT INTO restricted_sources VALUES (?)", [[s] for s in rs])


def load_fts(con: duckdb.DuckDBPyConnection) -> None:
    """Load DuckDB's full-text search extension (MIT), installing it on first use."""
    try:
        con.execute("LOAD fts")
    except duckdb.Error:
        con.execute("INSTALL fts")
        con.execute("LOAD fts")


def null_zero_values(con: duckdb.DuckDBPyConnection) -> int:
    """Turn stored parcel values of 0 or less into NULL (unknown) in an index built before
    the loader did so (value_or_null). Returns the rows changed; 0 once done."""
    n = 0
    for table in ("parcel_values", "value_history"):
        for col in ("appraised_total", "assessed_value"):
            row = con.execute(f"UPDATE {table} SET {col} = NULL WHERE {col} <= 0").fetchone()  # noqa: S608
            n += int(row[0]) if row else 0
    return n


def build_docket_fts(con: duckdb.DuckDBPyConnection) -> int:
    """Full-text index (DuckDB's MIT `fts` extension: BM25, English stemming) over docket
    entry text, so a search can find cases whose docket says "final judgment", "writ of
    garnishment" or "satisfaction" where the structured tables carry no such row. Rebuilt
    from docket_entries (small: one row per entry). Returns the rows indexed, or -1 when the
    extension cannot be installed (offline, first use): the rest of the index is unaffected
    and the docket search says so."""
    try:
        load_fts(con)
    except duckdb.Error:
        return -1
    con.execute("""
        CREATE OR REPLACE TABLE docket_text AS
        SELECT source_id || '|' || case_uid || '|' || coalesce(entry_no::VARCHAR, '')
                 || '|' || row_number() OVER () AS doc_id,
               source_id, case_uid, entry_no, entry_date, text
        FROM docket_entries WHERE text IS NOT NULL AND trim(text) <> ''""")
    con.execute("PRAGMA create_fts_index('docket_text', 'doc_id', 'text', "
                "stemmer = 'english', overwrite = 1)")  # fmt: skip
    row = con.execute("SELECT count(*) FROM docket_text").fetchone()
    return int(row[0]) if row else 0


def connect(db: Path | str = DEFAULT_DB, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open the catalog with the name and street macros the tables are keyed by."""
    if not read_only and isinstance(db, Path):
        db.parent.mkdir(parents=True, exist_ok=True)
        if not db.exists():
            # Written in an older storage format so readers on an older DuckDB (the MCP
            # server pins its own) can open it; DuckDB keeps a file's format on later writes.
            new = duckdb.connect()
            new.execute(f"ATTACH '{db}' AS cat (STORAGE_VERSION '{STORAGE_VERSION}')")
            new.close()
    con = duckdb.connect(str(db), read_only=read_only)
    if read_only:
        # Readers (search, the MCP servers, agents) run several at once on one machine; each
        # DuckDB caches up to 80% of RAM by default, so together they run it out of memory.
        con.execute(f"SET memory_limit = '{os.environ.get('EQUITY_DUCKDB_MEMORY', '4GB')}'")
    # Saved in the file when writable, so SQL clients (the MCP server) can call them too.
    kind = "TEMP MACRO" if read_only else "MACRO"
    stop = ", ".join(f"'{w}'" for w in STOP)
    con.execute(f"""
        CREATE OR REPLACE {kind} name_key(n) AS array_to_string(list_sort(list_distinct(
            list_filter(string_split(trim(regexp_replace(upper(coalesce(n, '')),
                '[^A-Z0-9]+', ' ', 'g')), ' '),
            lambda w: length(w) >= 1 AND w NOT IN ({stop})))), ' ');
    """)
    # The matcher's street_norm (equity.matching.review.street_macro), as a TEMP macro so a
    # read-only catalog can use it too.
    pairs = ", ".join(f"'{k}': '{v}'" for k, v in sorted(WORDS.items()))
    con.execute(f"""
        CREATE OR REPLACE {kind} street_norm(s) AS array_to_string(list_transform(
            list_filter(string_split(trim(regexp_replace(upper(coalesce(s, '')),
                '[^A-Z0-9 ]+', ' ', 'g')), ' '), lambda w: w <> ''),
            lambda w: coalesce(MAP {{{pairs}}}[w], w)), ' ');
    """)
    con.execute(address_macros(kind))  # an address line's parts (equity.mortgage_search)
    con.execute(f"""
        -- American Soundex (first letter + 3 digits; H and W do not separate equal codes).
        CREATE OR REPLACE {kind} sx_codes(sx_w) AS list_transform(string_split(sx_w, ''),
            lambda sx_ch: CASE WHEN sx_ch IN ('B', 'F', 'P', 'V') THEN '1'
                WHEN sx_ch IN ('C', 'G', 'J', 'K', 'Q', 'S', 'X', 'Z') THEN '2'
                WHEN sx_ch IN ('D', 'T') THEN '3' WHEN sx_ch = 'L' THEN '4'
                WHEN sx_ch IN ('M', 'N') THEN '5' WHEN sx_ch = 'R' THEN '6'
                WHEN sx_ch IN ('H', 'W') THEN 'h' ELSE '0' END);
        -- Lambda variables are named sx_* so the macros can be used inside other lambdas.
        CREATE OR REPLACE {kind} sx_noh(sx_c) AS
            list_filter(sx_c, lambda sx_a, sx_i: sx_i = 1 OR sx_a <> 'h');
        CREATE OR REPLACE {kind} sx_collapse(sx_c) AS
            list_filter(sx_c, lambda sx_b, sx_j: sx_j = 1 OR sx_b <> sx_c[sx_j - 1]);
        CREATE OR REPLACE {kind} soundex(sx_w) AS
            CASE WHEN regexp_full_match(coalesce(sx_w, ''), '[A-Z]+')
            THEN sx_w[1] || left(rpad(array_to_string(list_filter(
                sx_collapse(sx_noh(sx_codes(sx_w)))[2:], lambda sx_d: sx_d NOT IN ('0', 'h')),
                ''), 3, '0'), 3)
            ELSE sx_w END;
        -- A word's first letters as they sound (Metaphone's initial-letter rules: PH = F,
        -- C before A/O/U or a consonant = K, CHR = KR, WR = R, KN/GN/PN = N, PS = S, WH = W,
        -- Q = K, X = Z), so Soundex, which keeps the first letter, also pairs FLOYD and
        -- PHLOYD or CHRISTINE and KRISTINE (equity.search.INITIAL_SOUNDS, the same table).
        CREATE OR REPLACE {kind} phon_initial(ph_w) AS CASE
            {PHON_SQL}
            ELSE ph_w END;
        CREATE OR REPLACE {kind} sound_key(sk_w) AS soundex(phon_initial(sk_w));
        -- A parcel value of 0 or less is a missing value (whole counties come through as 0),
        -- never a $0 property: NULL, so equity reads unknown, not zero.
        CREATE OR REPLACE {kind} value_or_null(vn_x) AS CASE WHEN vn_x > 0 THEN vn_x END;
    """)
    con.execute(f"""
        -- Generational suffixes a printed name carries (name_key drops them): 'JR', 'SR II'...
        -- Two records whose suffixes differ are different people (a father and a son).
        CREATE OR REPLACE {kind} name_suffix(sf_n) AS nullif(array_to_string(list_sort(
            list_distinct(regexp_extract_all(regexp_replace(upper(coalesce(sf_n, '')),
                '[^A-Z0-9]+', ' ', 'g'), '\\b(JR|SR|II|III|IV)\\b'))), ' '), '');
    """)
    single, phrases = company_forms()
    forms = ", ".join(f"'{w}'" for w in (*STOP, *single))
    phrase_re = "\\b(" + "|".join(phrases) + ")\\b"
    con.execute(f"""
        -- An organization's name without punctuation or its legal form, so "Acme Holdings,
        -- L.L.C.", "ACME HOLDINGS LLC" and "Acme Holdings Limited Liability Company" compare
        -- equal (name_key splits L.L.C. into letters). Written-out forms go first, longest
        -- first, then single form words (company_forms).
        CREATE OR REPLACE {kind} org_key(ok_n) AS array_to_string(list_sort(list_distinct(
            list_filter(string_split(trim(regexp_replace(' ' || regexp_replace(regexp_replace(
                upper(coalesce(ok_n, '')), '[.'']', '', 'g'), '[^A-Z0-9]+', ' ', 'g') || ' ',
                '{phrase_re}', ' ', 'g')), ' '),
            lambda ok_w: length(ok_w) >= 1 AND ok_w NOT IN ({forms})))), ' ');
    """)
    con.execute(f"""
        -- Why a printed name cannot be a lead (NULL when it can): see NAME_FLAGS.
        CREATE OR REPLACE {kind} name_flag(nf_n) AS CASE
            WHEN NOT regexp_matches(name_key(nf_n), '[A-Z]{{2}}') THEN 'placeholder'
            WHEN regexp_matches(upper(nf_n), '{WITHHELD}') THEN 'withheld'
            WHEN regexp_matches(upper(nf_n), '{CONTINUED}') THEN 'continued'
            WHEN regexp_matches(upper(nf_n), '{GOVERNMENT}') THEN 'government'
            WHEN len(string_split(name_key(nf_n), ' ')) = 1 THEN 'one_word'
        END;
    """)
    if not read_only:
        _migrate(con)
        con.execute(SCHEMA)
        con.execute("ALTER TABLE names ADD COLUMN IF NOT EXISTS name_flag VARCHAR")
        # the signing date, read by equity.matching.same_debt; filled as sources are indexed
        con.execute("ALTER TABLE instruments ADD COLUMN IF NOT EXISTS executed_on DATE")
        sync_restricted(con)
        bankruptcy_facts.sync_courts(con)  # the facts read it: today's config/courts.yaml
        _load_nicknames(con)
        con.execute(VIEWS)
        con.execute(CANDIDATES_MACRO)
        con.execute(PARCEL_FACTS_MACRO)
        con.execute(chain_of_title.MACROS)
    return con


# Name flags (fixed patterns on the printed name, upper-cased). A flagged name stays in the
# index and in search results (ranked after clean names) but is never a lead.
#   placeholder  no two-letter word ("39005 | A01-001-0-0001-00": Ohio's statewide view)
#   withheld     the source withholds or lacks the owner ("Name withheld by request.")
#   continued    a name split across records ("... INC (CONT'D #1 OF #4)")
#   government   a public body: usually the creditor, or tax-exempt property
#   one_word     a single word: a surname alone is never a match
WITHHELD = ("WITHHELD|CONFIDENTIAL|REDACTED|NOT AVAILABLE|UNKNOWN OWNER|OWNER UNKNOWN|"
            "CURRENT OWNER|\\bOCCUPANT\\b|NAME NOT|NO NAME")  # fmt: skip
CONTINUED = "CONT''?D\\b|\\bCONTINUED\\b|#\\s*[0-9]+\\s+OF\\s+#?\\s*[0-9]+"
GOVERNMENT = (
    "^(THE )?(CITY|COUNTY|STATE|VILLAGE|TOWN|TOWNSHIP|PARISH|BOROUGH|COMMONWEALTH) OF\\b|"
    "\\bTREASURER\\b|\\bUNITED STATES\\b|\\bHOUSING AUTHORITY\\b|\\bLAND BANK\\b|"
    "\\bBOARD OF (EDUCATION|COMMISSIONERS|TRUSTEES)\\b|\\bSCHOOL DISTRICT\\b|"
    "\\bDEPARTMENT OF\\b|\\bREDEVELOPMENT AUTHORITY\\b|\\bPORT AUTHORITY\\b"
)  # fmt: skip


def _load_nicknames(con: duckdb.DuckDBPyConnection) -> None:
    """Fill the nicknames table once from equity/data/nicknames.csv (see equity/data/README):
    every pair of given names that share a canonical name, both ways (BOB <-> ROBERT, and
    BOB <-> ROB through ROBERT), upper case."""
    if con.execute("SELECT count(*) FROM nicknames").fetchone() != (0,):
        return
    from importlib import resources

    path = resources.files("equity.data").joinpath("nicknames.csv")
    with resources.as_file(path) as csv:
        con.execute("""
            INSERT INTO nicknames
            WITH t AS (SELECT upper(name1) AS canon, upper(name2) AS nick
                       FROM read_csv(?, header = true) WHERE relationship = 'has_nickname'),
            groups AS (SELECT canon, canon AS word FROM t UNION SELECT canon, nick FROM t)
            SELECT DISTINCT a.word, b.word FROM groups a JOIN groups b USING (canon)
            WHERE a.word <> b.word AND regexp_full_match(a.word, '[A-Z]+')
              AND regexp_full_match(b.word, '[A-Z]+')
        """, [str(csv)])  # fmt: skip


def _migrate(con: duckdb.DuckDBPyConnection) -> None:
    """Catalogs built before name_words held name_keys: rebuild it (and word_sounds) from
    the indexed names, so a catalog never needs a full re-index for a layout change."""
    cols = {r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'name_words'"
    ).fetchall()}  # fmt: skip
    if "party_id" not in cols:
        return
    con.execute("""
        CREATE OR REPLACE TABLE name_words AS
        SELECT DISTINCT unnest(string_split(name_key, ' ')) AS word, name_key, source_id
        FROM names WHERE name_key <> ''
        UNION
        SELECT DISTINCT unnest(string_split(name_key, ' ')), name_key, source_id
        FROM businesses WHERE name_key <> ''
    """)
    con.execute("CREATE TABLE IF NOT EXISTS word_sounds (word VARCHAR PRIMARY KEY, sound VARCHAR)")
    con.execute("INSERT OR IGNORE INTO word_sounds "
                "SELECT DISTINCT word, soundex(word) FROM name_words")  # fmt: skip


class FileSource:
    """Parquet parts of a local lake directory (data/lake/<source>/<table>/*.parquet)."""

    def __init__(self, lake: Path = LAKE) -> None:
        self.lake = lake

    def sources(self, only: Iterable[str] | None = None) -> list[str]:
        ids = sorted(p.parent.name for p in self.lake.glob("*/_counts.json"))
        return ids if only is None else [s for s in ids if s in set(only)]

    def gone(self, source_id: str) -> bool:
        """Whether the source's folder is no longer there. A folder without _counts.json is a
        build under way, not a source removed."""
        return self.lake.is_dir() and not (self.lake / source_id).exists()

    def offloaded(self, source_id: str) -> bool:
        """Whether its Parquet was moved to storage: what is here since is not the whole build
        (a full build takes the marker away)."""
        return (self.lake / source_id / "_offloaded").exists()

    def version(self, source_id: str) -> str:
        src = self.lake / source_id
        h = hashlib.sha256(INDEX_VERSION.encode() + (src / "_counts.json").read_bytes())
        for m in sorted((src / "_parts").glob("*.json")):
            h.update(m.name.encode() + m.read_bytes())
        return h.hexdigest()[:16]

    def files(self, source_id: str, table: str) -> list[str]:
        return sorted(str(p) for p in (self.lake / source_id / table).glob("*.parquet"))

    def stamp(self, source_id: str, table: str, name: str | None = None) -> str:
        """A short hash of a table's Parquet files (names, sizes, modification times), or of
        the one file so named: it changes when a rule rewrites them."""
        h = hashlib.sha256()
        for p in sorted((self.lake / source_id / table).glob(name or "*.parquet")):
            st = p.stat()
            h.update(f"{p.name}:{st.st_size}:{st.st_mtime_ns};".encode())
        return h.hexdigest()[:12]

    def counts(self, source_id: str) -> dict[str, int]:
        """Rows built per lake table (its _counts.json)."""
        counts = json.loads((self.lake / source_id / "_counts.json").read_text() or "{}")
        return {t: n for t, n in counts.items() if n}

    def tables(self, source_id: str) -> set[str]:
        """Lake tables this source built rows for."""
        return set(self.counts(source_id))

    def sizes(self, source_id: str, table: str) -> list[int]:
        """Bytes of each of a table's Parquet files."""
        return [Path(f).stat().st_size for f in self.files(source_id, table)]

    # The matcher's output lives beside the lake: data/derived/<state>/<file>.parquet.
    def derived(self) -> dict[str, dict[str, str]]:
        """{state: {file stem: path}} for every state with matcher output."""
        root = self.lake.parent / "derived"
        out: dict[str, dict[str, str]] = {}
        for d in sorted(p for p in root.glob("*") if p.is_dir() and len(p.name) <= 3):
            files = {f.stem: str(f) for f in sorted(d.glob("*.parquet")) if f.stem in MATCHER}
            if files:
                out[d.name.upper()] = files
        return out

    def derived_version(self, state: str, files: dict[str, str]) -> str:
        h = hashlib.sha256(INDEX_VERSION.encode())
        for stem, path in sorted(files.items()):
            st = Path(path).stat()
            h.update(f"{stem}:{st.st_size}:{st.st_mtime_ns}".encode())
        return h.hexdigest()[:16]


class RemoteSource:
    """Parquet parts in the object-storage bucket, read over HTTPS (equity.lake_sync.Store)."""

    def __init__(self, store: Any) -> None:
        self.store = store
        self._bundles: dict[str, str] = {}

    def sources(self, only: Iterable[str] | None = None) -> list[str]:
        """Built sources (a bundle with _counts.json). Bundles are probed in parallel with a
        single retry: a folder without one (unfinished, not a source, or not readable just
        now) is skipped. Being skipped is no proof a source is gone: ask `gone`."""
        from concurrent.futures import ThreadPoolExecutor
        from dataclasses import replace

        if only is None:
            _, dirs = self.store.list_dir("")
        else:
            dirs = list(only)
        probe = replace(self.store, retries=1, log=lambda _m: None)

        def one(sid: str) -> tuple[str, str | None]:
            try:
                return sid, probe.download(f"{sid}/_state.json").decode()
            except Exception:
                return sid, None

        with ThreadPoolExecutor(16) as ex:
            found = dict(ex.map(one, sorted(set(dirs))))
        out = []
        for sid, text in sorted(found.items()):
            if text is not None and "_counts.json" in json.loads(text):
                self._bundles[sid] = text
                out.append(sid)
        return out

    def gone(self, source_id: str) -> bool:
        """Whether storage lists nothing at all under the source's folder. A listing that fails
        raises: an error is not an answer."""
        files, dirs = self.store.list_dir(f"{source_id}/")
        return not files and not dirs

    def version(self, source_id: str) -> str:
        text = self._bundles.get(source_id)
        if text is None:
            text = self.store.download(f"{source_id}/_state.json").decode()
        return hashlib.sha256(INDEX_VERSION.encode() + text.encode()).hexdigest()[:16]

    def counts(self, source_id: str) -> dict[str, int]:
        """Rows built per lake table (_counts.json in its bundle)."""
        if source_id not in self._bundles:
            self._bundles[source_id] = self.store.download(f"{source_id}/_state.json").decode()
        counts = json.loads(json.loads(self._bundles[source_id]).get("_counts.json", "{}"))
        return {t: n for t, n in counts.items() if n}

    def tables(self, source_id: str) -> set[str]:
        """Lake tables this source built rows for."""
        return set(self.counts(source_id))

    def sizes(self, source_id: str, table: str) -> list[int]:
        """Bytes of each of a table's Parquet files (one listing, nothing downloaded)."""
        files, _ = self.store.list_dir(f"{source_id}/{table}/")
        return [int(size) for n, size in files.items() if n.endswith(".parquet")]

    def stamp(self, source_id: str, table: str, name: str | None = None) -> str:
        """A short hash of a table's Parquet files in the bucket (names and sizes), or of the
        one file so named: it changes when a rule rewrites them."""
        files, _ = self.store.list_dir(f"{source_id}/{table}/")
        h = hashlib.sha256()
        for n, size in sorted(files.items()):
            if n.endswith(".parquet") and (name is None or n == name):
                h.update(f"{n}:{size};".encode())
        return h.hexdigest()[:12]

    def files(self, source_id: str, table: str) -> list[str]:
        files, _ = self.store.list_dir(f"{source_id}/{table}/")
        base = f"{self.store.base_url}/object/{self.store.bucket}/{source_id}/{table}"
        return [f"{base}/{n}" for n in sorted(files) if n.endswith(".parquet")]

    def derived(self) -> dict[str, dict[str, str]]:
        """{state: {file stem: url}} for every state whose matcher output is in the bucket."""
        _, states = self.store.list_dir("derived/")
        out: dict[str, dict[str, str]] = {}
        self._derived_sizes: dict[str, dict[str, int]] = {}
        for st in sorted(x for x in states if len(x) <= 3):
            listed, _ = self.store.list_dir(f"derived/{st}/")
            base = f"{self.store.base_url}/object/{self.store.bucket}/derived/{st}"
            files = {n[: -len(".parquet")]: f"{base}/{n}" for n in sorted(listed)
                     if n.endswith(".parquet") and n[: -len(".parquet")] in MATCHER}  # fmt: skip
            if files:
                out[st.upper()] = files
                self._derived_sizes[st.upper()] = {n: int(v) for n, v in listed.items()}
        return out

    def derived_version(self, state: str, files: dict[str, str]) -> str:
        sizes = getattr(self, "_derived_sizes", {}).get(state, {})
        text = INDEX_VERSION + json.dumps(sorted(sizes.items()))
        return hashlib.sha256(text.encode()).hexdigest()[:16]


# Matcher output files loaded per state as m_<stem> tables (equity.matching.resolve,
# .bankruptcy, .transfers, .equity). Columns beyond the core ones in SCHEMA are added on load.
# Supplement table -> (lake table, its columns, columns of which a row needs at least one
# filled to be worth keeping; empty keeps every row). Only current rows are loaded.
SUPPLEMENTS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "assessment_ratios": ("assessment_ratio", ("source_id", "geo_level", "geo_id", "geo_name",
                          "year", "property_class", "ratio_kind", "ratio_pct"), ()),
    "house_prices": ("house_price_index", ("source_id", "geo_level", "geo_id", "year",
                     "period", "index_value", "annual_change_pct"), ()),
    "bankruptcies": ("bankruptcy", ("source_id", "case_uid", "chapter", "petition_on",
                     "discharge_on", "dismissed_on", "converted_on", "asset_case"), ()),
    "tax_delinquencies": ("tax_delinquency_snapshot", ("source_id", "parcel_uid",
                          "certificate_no", "status_raw", "times_listed", "observed_on"), ()),
    "docket_entries": ("docket_entry", ("source_id", "case_uid", "entry_no", "entry_date",
                       "text"), ()),
    "parcel_links": ("parcel_link", ("source_id", "from_parcel_uid", "to_parcel_uid",
                     "link_type", "detail"), ()),
    "judgment_terms": ("judgment", ("source_id", "case_uid", "judgment_uid", "principal",
                       "interest", "costs", "rate", "lien_instrument_uid"),
                       ("principal", "interest", "costs", "rate", "lien_instrument_uid")),
    "owner_types": ("owner_snapshot", ("source_id", "party_id", "parcel_uid", "owner_type"),
                    ("owner_type",)),
    "value_parts": ("parcel_assessment", ("source_id", "parcel_uid", "tax_year",
                    "appraised_land", "appraised_bldg", "tax_class"),
                    ("appraised_land", "appraised_bldg", "tax_class")),
    "ownership_sales": ("ownership_period", ("source_id", "parcel_uid", "party_id", "valid_from",
                        "sale_price", "deed_book", "deed_page"), ("sale_price",)),
    "value_estimates": ("value_estimate", ("source_id", "parcel_uid", "basis", "provider",
                        "as_of", "value"), ("value",)),
    "business_addresses": ("business", ("source_id", "sos_id", "principal_address_id",
                           "mailing_address_id"), ("principal_address_id", "mailing_address_id")),
    "instrument_facts": ("instrument_fact", ("source_id", "instrument_uid", "fact", "value_num",
                         "value_text", "source_field"), ()),
    "judgment_classes": ("judgment_lien_filing", ("source_id", "instrument_uid",
                         "judgment_class"), ("judgment_class",)),
    "bankruptcy_events": ("bankruptcy_event", ("source_id", "case_uid", "event", "event_date",
                          "chapter_to"), ()),
    "judgment_ids": ("judgment", ("source_id", "case_uid", "judgment_uid", "entered_on",
                     "principal", "judgment_type"), ()),
    "judgment_events": ("judgment_event", ("source_id", "judgment_uid", "event", "event_date",
                        "amount"), ()),
    "judgment_obligors": ("judgment_obligor", ("source_id", "judgment_uid", "party_id", "role",
                          "liability", "liable_amount"), ()),
    "tax_sale_events": ("tax_sale_event", ("source_id", "parcel_uid", "record_key", "event",
                        "event_date", "tax_year", "amount", "certificate_no", "status_raw"), ()),
    "lender_listings": ("parcel_lender_listing", ("source_id", "parcel_uid", "listed_as",
                        "code_name", "listing_kind", "tax_year", "observed_on"), ()),
    "forced_sales": ("forced_sale", ("source_id", "sale_uid", "sale_type", "parcel_uid",
                     "case_uid", "foreclosed_uid", "status", "scheduled_on", "held_on",
                     "opening_bid", "winning_bid", "surplus_amount", "record_key"), ()),
    "parcel_points": ("parcel_geometry", ("source_id", "parcel_uid", "lon", "lat",
                      "location_method"), ("lon",)),
    "listing_numbers": ("instrument", ("source_id", "instrument_uid", "instrument_number"),
                        ("instrument_number",)),
    "role_last_seen": ("business_role", ("source_id", "sos_id", "party_id", "role", "valid_to"),
                       ("valid_to",)),
    "instrument_cases": ("instrument_case", ("source_id", "row_id", "rule_version",
                         "instrument_uid", "recorded_on", "case_number_norm", "case_uid",
                         "case_source_id", "court_id", "case_filed_on"), ()),
    "court_land": ("rule_output", ("source_id", "row_id", "rule_id", "rule_version",
                   "subject_id", "result", "citations"), ()),
    "untied_documents": ("data_issue", ("source_id", "detail"), ("detail",)),
    "legal_texts": ("instrument", ("source_id", "instrument_uid", "legal_desc_raw"),
                    ("legal_desc_raw",)),
}  # fmt: skip
# Lake tables rules write after a source's build (not in its _counts.json, and not part of its
# version): their supplements load whenever the files a table reads change (Source.stamp).
RULE_TABLES = frozenset({"instrument_case", "judgment_lien_filing", "rule_output"})
# Supplements that read only some files of their lake table (by file name).
SUPPLEMENT_FILES: dict[str, str] = {"court_land": "court_land.parquet"}
# Supplements read from only some sources (the rest get no rows): the listing numbers of the
# sources config/parcel_context.yaml lists, the legals of those config/parcel_lots.yaml lists.
SUPPLEMENT_SOURCES: dict[str, Any] = {
    "listing_numbers": parcel_context.numbered_source,
    "legal_texts": lambda sid: sid in {x.source_id for x in legal_lots.layouts()},
}
# A further condition on the lake rows, used when the lake table has the column it names.
SUPPLEMENT_WHERE: dict[str, tuple[str, str]] = {
    "parcel_points": ("valid_to", "valid_to IS NULL"),
    "court_land": ("rule_id", "rule_id LIKE 'court_land.%'"),
    "untied_documents": ("issue_code", "issue_code = 'no_parcel_id'"),
}
LEGACY_SUPPLEMENTS = ("assessment_ratios", "house_prices", "bankruptcies", "tax_delinquencies",
                      "docket_entries", "parcel_links", "judgment_terms", "owner_types",
                      "value_parts")  # fmt: skip
# Each table's own version: bump one and only that table reloads, for every source.
SUPPLEMENT_VERSIONS = {t: "1" for t in SUPPLEMENTS}


def index_supplements(
    con: duckdb.DuckDBPyConnection,
    source: Any,
    states: Iterable[str] | None = None,
    force: bool = False,
    log: Any = print,
    only: Iterable[str] | None = None,
) -> list[str]:
    """Load the supplement tables for every source (or just `only`) whose version changed (all
    its tables),
    and for every source a table whose SUPPLEMENT_VERSIONS entry changed (that table only).
    A source's rows are replaced in one transaction. Returns the sources loaded."""
    want = {s.upper() for s in states} if states else None
    known = {str(sid): (str(v), json.loads(c or "{}").get("_versions", {}))
             for sid, v, c in con.execute(
                 "SELECT source_id, version, counts FROM supplement_runs").fetchall()}  # fmt: skip
    lakes = {lake for lake, _c, _f in SUPPLEMENTS.values()}
    done = []
    for sid in source.sources(only):
        if want is not None and _state_of(sid) not in want:
            continue
        version = source.version(sid)
        before, versions = known.get(sid, ("", {}))
        legacy = hashlib.sha256(("1" + version).encode()).hexdigest()[:16]
        if before == legacy:  # written before per-table versions: the first nine tables at "1"
            before, versions = version, {t: "1" for t in LEGACY_SUPPLEMENTS}
        want_versions = _supplement_versions(source, sid)
        if force or before != version:
            tables = list(SUPPLEMENTS)
        else:
            tables = [t for t in SUPPLEMENTS if versions.get(t) != want_versions[t]]
        if not tables:
            continue
        built = source.tables(sid)
        reads = {lake for t in tables if (lake := SUPPLEMENTS[t][0]) in built}
        away = _offloaded(source, sid)
        # a table the build has rows of and no file here holds keeps the rows it has, and is
        # tried again next time (its version is not noted)
        if lost := [x for x in sorted(reads) if away or not source.files(sid, x)]:
            log(f"{sid}: kept what the supplements had of {', '.join(lost)}: no files")
            unread = {t for t in tables if SUPPLEMENTS[t][0] in lost}
            tables = [t for t in tables if t not in unread]
            want_versions = {t: v for t, v in want_versions.items() if t not in unread}
            if before == version and not tables:
                continue  # nothing was loaded, so nothing changed
        has = (source.tables(sid) | RULE_TABLES) & lakes
        con.execute("BEGIN TRANSACTION")
        try:
            row = con.execute("SELECT counts FROM supplement_runs WHERE source_id = ?",
                              [sid]).fetchone()  # fmt: skip
            counts = {k: v for k, v in json.loads((row[0] if row else None) or "{}").items()
                      if k not in tables and k != "_versions"}  # fmt: skip
            for table in tables:
                lake, cols, keep = SUPPLEMENTS[table]
                con.execute(f"DELETE FROM {table} WHERE source_id = ?", [sid])  # noqa: S608
                only = SUPPLEMENT_SOURCES.get(table)
                files = source.files(sid, lake) if lake in has and (
                    only is None or only(sid)) else []  # fmt: skip
                if table in SUPPLEMENT_FILES:
                    files = [f for f in files
                             if f.rsplit("/", 1)[-1] == SUPPLEMENT_FILES[table]]  # fmt: skip
                if not files:
                    continue
                present = _columns(con, files)
                filled = [c for c in keep if c in present]
                if keep and not filled:
                    continue  # none of the columns that make a row useful
                conds = ["superseded_at IS NULL"] if "superseded_at" in present else []
                if filled:
                    conds.append("(" + " OR ".join(f"{c} IS NOT NULL" for c in filled) + ")")
                col, cond = SUPPLEMENT_WHERE.get(table, ("", ""))
                if col in present:
                    conds.append(cond)
                # a rule's table may carry no source_id: the folder's source is its source
                sid_sql = "'" + sid.replace("'", "''") + "'"
                select = ", ".join(c if c in present
                                   else f"{sid_sql} AS source_id" if c == "source_id"
                                   else f"NULL AS {c}" for c in cols)  # fmt: skip
                where = f" WHERE {' AND '.join(conds)}" if conds else ""
                reader = "read_parquet(?, union_by_name = true)"
                con.execute(f"INSERT INTO {table} SELECT {select} FROM {reader}{where}",  # noqa: S608
                            [files])  # fmt: skip
                n = con.execute(f"SELECT count(*) FROM {table} WHERE source_id = ?",  # noqa: S608
                                [sid]).fetchone()  # fmt: skip
                if n and n[0]:
                    counts[table] = int(n[0])
            con.execute("DELETE FROM supplement_runs WHERE source_id = ?", [sid])
            con.execute("INSERT INTO supplement_runs VALUES (?, ?, ?, ?)",
                        [sid, version, datetime.now(UTC),
                         json.dumps({**counts, "_versions": want_versions})])  # fmt: skip
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        done.append(sid)
        loaded = {t: counts[t] for t in tables if t in counts}
        if loaded:
            log(f"supplements {sid}: " + ", ".join(f"{k} {v:,}" for k, v in loaded.items()))
    return done


def _supplement_versions(source: Any, sid: str) -> dict[str, str]:
    """Each supplement's version for one source: SUPPLEMENT_VERSIONS, and for a table read
    from a rule's lake table (RULE_TABLES) that plus a stamp of the files it reads, so a rule
    rerun reloads it without a new build of the source."""
    out = dict(SUPPLEMENT_VERSIONS)
    stamp = getattr(source, "stamp", None)
    for table, (lake, _cols, _keep) in SUPPLEMENTS.items():
        if lake in RULE_TABLES and stamp is not None:
            out[table] += ":" + stamp(sid, lake, SUPPLEMENT_FILES.get(table))
    return out


MATCHER = ("matches", "debtor_summary", "people", "person_of", "bankruptcy_flags",
           "transfer_flags", "mortgage_status", "action_gate", "death_flags",
           "claim_assignment")  # fmt: skip


def index_matcher(
    con: duckdb.DuckDBPyConnection, source: Any, force: bool = False, log: Any = print,
    states: Iterable[str] | None = None,
) -> list[str]:  # fmt: skip
    """Load each state's matcher output (or just that of `states`) into m_* tables (replacing
    that state's rows) when its files changed. Returns the states loaded."""
    want = {s.upper() for s in states} if states is not None else None
    known = dict(con.execute("SELECT state, version FROM matcher_runs").fetchall())
    done = []
    for state, files in source.derived().items():
        if want is not None and state.upper() not in want:
            continue
        version = source.derived_version(state, files)
        if not force and known.get(state) == version:
            continue
        con.execute("BEGIN TRANSACTION")
        try:
            counts = {}
            for stem in MATCHER:
                table = f"m_{stem}"
                con.execute(f"DELETE FROM {table} WHERE state = ?", [state])  # noqa: S608
                if stem not in files:
                    continue
                add_missing_columns(con, table, files[stem])
                con.execute(f"INSERT INTO {table} BY NAME SELECT ? AS state, * "  # noqa: S608
                            "FROM read_parquet(?)", [state, files[stem]])  # fmt: skip
                counts[stem] = int(con.execute(
                    f"SELECT count(*) FROM {table} WHERE state = ?", [state]  # noqa: S608
                ).fetchone()[0])  # type: ignore[index]  # fmt: skip
            con.execute("DELETE FROM matcher_runs WHERE state = ?", [state])
            con.execute("INSERT INTO matcher_runs VALUES (?, ?, ?, ?)",
                        [state, version, datetime.now(UTC), json.dumps(counts)])  # fmt: skip
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        done.append(state)
        log(f"matcher {state}: " + ", ".join(f"{k} {v:,}" for k, v in counts.items()))
    return done


def _state_of(source_id: str) -> str:
    head = source_id.split(".")
    if head[0] == "us" and len(head) > 2 and head[2] == "rss":
        return head[1][:2].upper()
    return head[0].upper()


def _columns(con: duckdb.DuckDBPyConnection, files: list[str]) -> set[str]:
    rows = con.execute(
        "SELECT name FROM parquet_schema(?) WHERE name <> 'duckdb_schema'", [files]
    ).fetchall()
    return {str(r[0]) for r in rows}


def _expr(sql: str, have: set[str]) -> str:
    """The column SQL for this source's Parquet: a plain column or name_key(column) becomes
    NULL when the column is missing; coalesce(a, b) keeps the columns that exist."""
    if sql.startswith("coalesce("):
        args = [a.strip() for a in sql[len("coalesce(") : -1].split(",")]
        kept = [a for a in args if a in have]
        return f"coalesce({', '.join(kept)})" if kept else "NULL"
    m = re.fullmatch(r"(name_key|name_flag|value_or_null)\((\w+)\)", sql)
    col = m.group(2) if m else sql
    return sql if col in have else "NULL"


class MissingFilesError(RuntimeError):
    """A source's build counts rows of a table that no Parquet file here holds."""


def _offloaded(source: Any, source_id: str) -> bool:
    ask = getattr(source, "offloaded", None)  # storage itself holds every file
    return bool(ask and ask(source_id))


def require_files(source: Any, source_id: str) -> None:
    """Raise when a table this source built rows of has no file, or its Parquet was moved to
    storage (_offloaded) and only what was written since is here: indexing it would put nothing,
    or a part, in place of its rows."""
    if _offloaded(source, source_id):
        raise MissingFilesError("its files were moved to storage")
    lost = [t for t in sorted(source.tables(source_id) & set(LAKE_TABLES))
            if not source.files(source_id, t)]  # fmt: skip
    if lost:
        raise MissingFilesError(f"no files for {', '.join(lost)}")


# Tables with a source_id that come from config, or are read off the index itself.
CONFIG_TABLES = ("restricted_sources", "restricted_types", "restricted_documents",
                 "restricted_parties", "deed_subtypes")  # fmt: skip


def source_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Every stored table with rows per source, built or derived (not locators: a drop removes
    them all; not the registers of sources themselves)."""
    skip = {"sources", "dropped_sources", *CONFIG_TABLES}
    return sorted(str(r[0]) for r in con.execute(
        "SELECT DISTINCT table_name FROM duckdb_columns() JOIN duckdb_tables() "
        "USING (database_name, schema_name, table_name) WHERE column_name = 'source_id' "
        "AND NOT duckdb_tables.internal AND NOT duckdb_tables.temporary").fetchall()
        if r[0] not in skip and not str(r[0]).startswith("at_"))  # fmt: skip


# Where a record points at an address.
ADDRESS_COLUMNS = (("names", "address_id"), ("parcels", "situs_address_id"),
                   ("business_addresses", "principal_address_id"),
                   ("business_addresses", "mailing_address_id"))  # fmt: skip
LEFTOVER_CHUNK = 10_000_000  # addresses compared at once (all of them do not fit the memory)


def drop_source(con: duckdb.DuckDBPyConnection, source_id: str) -> dict[str, int]:
    """Take a removed source out of every table: its rows wherever a table has a source_id,
    then the addresses and words that only it used. Returns rows deleted per table. The leads
    and other tables without a source_id are stored again by compact."""
    drop_locators(con)  # rows move
    out: dict[str, int] = {}

    def delete(table: str, where: str, args: list[str] | None = None) -> None:
        n = con.execute(f"DELETE FROM {table} WHERE {where}", args or []).fetchone()  # noqa: S608
        if n and n[0]:
            out[table] = int(n[0])

    con.execute("BEGIN TRANSACTION")
    try:
        mine = " UNION ".join(f"SELECT {c} AS address_id FROM {t} WHERE source_id = $s"  # noqa: S608
                              for t, c in ADDRESS_COLUMNS)  # fmt: skip
        con.execute(f"CREATE OR REPLACE TEMP TABLE _gone_addresses AS {mine}", {"s": source_id})
        words = "SELECT DISTINCT word FROM name_words WHERE source_id = ?"
        con.execute(f"CREATE OR REPLACE TEMP TABLE _gone_words AS {words}", [source_id])
        states: set[str] = set()  # whose matcher rows go: loaded again if the source is back
        for t in source_tables(con):
            if t.startswith("m_"):
                states |= {str(s) for (s,) in con.execute(
                    f"SELECT DISTINCT state FROM {t} WHERE source_id = ?",  # noqa: S608
                    [source_id]).fetchall()}  # fmt: skip
            delete(t, "source_id = ?", [source_id])
        # those another source uses too stay
        for held, table, col in (*(("address", t, c) for t, c in ADDRESS_COLUMNS),
                                 ("word", "name_words", "word")):  # fmt: skip
            mine, key = ("_gone_words", "word") if held == "word" else (
                "_gone_addresses", "address_id")  # fmt: skip
            con.execute(f"CREATE OR REPLACE TEMP TABLE _used AS SELECT DISTINCT {col} AS k "  # noqa: S608
                        f"FROM {table} WHERE {col} IN (SELECT {key} FROM {mine})")  # fmt: skip
            con.execute(f"DELETE FROM {mine} WHERE {key} IN (SELECT k FROM _used)")  # noqa: S608
        delete("addresses", "address_id IN (SELECT address_id FROM _gone_addresses)")
        delete("word_sounds", "word IN (SELECT word FROM _gone_words)")
        delete("word_edits", "word IN (SELECT word FROM _gone_words)")
        con.execute("DELETE FROM sources WHERE source_id = ?", [source_id])
        con.execute("INSERT OR REPLACE INTO dropped_sources VALUES (?, ?, ?)",
                    [source_id, datetime.now(UTC), ",".join(sorted(states))])  # fmt: skip
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    con.execute("DROP TABLE IF EXISTS _gone_addresses")
    con.execute("DROP TABLE IF EXISTS _gone_words")
    con.execute("DROP TABLE IF EXISTS _used")
    return out


def leftovers(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, int]]:
    """Rows of sources the index does not list, by table and source; and, under
    "(nothing uses)", addresses and words no record points at. Reads only."""
    out: dict[str, dict[str, int]] = {}
    for t in source_tables(con):
        rows = con.execute(f"""
            SELECT source_id, count(*) FROM {t}
            WHERE source_id NOT IN (SELECT source_id FROM sources) GROUP BY 1 ORDER BY 1
        """).fetchall()  # noqa: S608
        if rows:
            out[t] = {str(s): int(n) for s, n in rows}
    parts = 1 + _count(con, "addresses") // LEFTOVER_CHUNK
    lost = 0
    for i in range(parts):
        used = " UNION ALL ".join(
            f"SELECT {c} AS k FROM {t} WHERE hash({c}) % {parts} = {i}"  # noqa: S608
            for t, c in ADDRESS_COLUMNS
        )
        row = con.execute(f"""
            SELECT count(*) FROM (SELECT address_id FROM addresses
                                  WHERE hash(address_id) % {parts} = {i}) a
            ANTI JOIN ({used}) u ON u.k = a.address_id""").fetchone()  # noqa: S608
        lost += int(row[0]) if row else 0
    # every indexed word is in word_sounds
    row = con.execute("SELECT count(DISTINCT word) FROM name_words").fetchone()
    words = _count(con, "word_sounds") - (int(row[0]) if row else 0)
    for t, n in (("addresses", lost), ("word_sounds", words)):
        if n:
            out[t] = {"(nothing uses)": n}
    return out


def index_source(con: duckdb.DuckDBPyConnection, source: Any, source_id: str) -> dict[str, int]:
    """Replace one source's rows in every catalog table. Returns rows written per table.
    Raises MissingFilesError, before anything is deleted, when its build says it has rows of a
    table and no file holds them."""
    require_files(source, source_id)
    # payoff_links with the references it wrote: the build's end works both out again
    for t in (*PER_SOURCE, "payoff_links"):
        con.execute(f"DELETE FROM {t} WHERE source_id = ?", [source_id])  # noqa: S608
    counts: dict[str, int] = {}
    for table, (lake_table, cols, current) in INDEXED.items():
        files = source.files(source_id, lake_table)
        if not files:
            continue
        have = _columns(con, files)
        select = ", ".join(_expr(sql, have) for sql in cols.values())
        if "superseded_at" not in have:
            if not current:
                continue  # no history kept by this source
            where = ""
        else:
            where = f" WHERE superseded_at IS {'' if current else 'NOT '}NULL"
        con.execute(f"INSERT INTO {table} ({', '.join(cols)}) SELECT {select} "  # noqa: S608
                    f"FROM read_parquet(?, union_by_name = true){where}", [files])  # fmt: skip
        counts[table] = int(con.execute(
            f"SELECT count(*) FROM {table} WHERE source_id = ?", [source_id]  # noqa: S608
        ).fetchone()[0])  # type: ignore[index]  # fmt: skip
    con.execute("DELETE FROM restricted_parties WHERE source_id = ?", [source_id])
    if _sync_restricted_docs(con, source_id):
        # who is named on a child-support or medical lien is not searched
        for table, gone in restricted_docs.withhold(con, source_id).items():
            if table in counts:
                counts[table] -= gone
    files = source.files(source_id, "parcel_assessment")
    if files:
        have = _columns(con, files)
        home = "homestead" if "homestead" in have else "NULL"
        where = "WHERE superseded_at IS NULL" if "superseded_at" in have else ""
        con.execute(f"""
            INSERT INTO parcel_values
            SELECT source_id, parcel_uid, tax_year, value_or_null(appraised_total),
                   value_or_null(assessed_value), {home}
            FROM read_parquet(?, union_by_name = true) {where}
            QUALIFY row_number() OVER (PARTITION BY parcel_uid
                                       ORDER BY tax_year DESC, valid_from DESC) = 1
        """, [files])  # noqa: S608  # fmt: skip
        counts["parcel_values"] = int(con.execute(
            "SELECT count(*) FROM parcel_values WHERE source_id = ?", [source_id]
        ).fetchone()[0])  # type: ignore[index]  # fmt: skip
    files = source.files(source_id, "address")
    if files:
        con.execute("""
            INSERT INTO addresses
            SELECT r.address_id, any_value(r.line1), any_value(r.city), any_value(r.state),
                   any_value(r.zip5), any_value(street_norm(r.line1))
            FROM read_parquet(?, union_by_name = true) r
            ANTI JOIN addresses x ON x.address_id = r.address_id
            GROUP BY r.address_id
        """, [files])  # fmt: skip
    con.execute("""
        INSERT INTO name_words
        SELECT DISTINCT word, name_key, source_id FROM (
            SELECT unnest(string_split(name_key, ' ')) AS word, name_key, source_id
            FROM (SELECT name_key, source_id FROM names WHERE source_id = ? AND name_key <> ''
                  UNION
                  SELECT name_key, source_id FROM businesses
                  WHERE source_id = ? AND name_key <> ''))
        -- Initials find nothing useful on their own; a name with no 2-letter word is a
        -- placeholder (Ohio's statewide view: "39005 | A01-001-0-0001-00"), not a name.
        WHERE length(word) >= 2 AND regexp_matches(name_key, '[A-Z]{2}')
          AND name_key NOT IN (SELECT name_key FROM names WHERE source_id = ?
                               AND name_flag IN ('placeholder', 'withheld'))
    """, [source_id, source_id, source_id])  # fmt: skip
    con.execute(f"""
        INSERT INTO word_edits {EDITS_SQL.format(words=
            "SELECT DISTINCT word FROM name_words WHERE source_id = ? "
            "AND word NOT IN (SELECT word FROM word_sounds)")}
    """, [source_id])  # noqa: S608  # fmt: skip
    con.execute("""
        INSERT OR IGNORE INTO word_sounds
        SELECT DISTINCT word, soundex(word) FROM name_words WHERE source_id = ?
    """, [source_id])  # fmt: skip
    return counts


# word_edits rows for a set of words: (the word, the word) and (word minus one letter, word),
# alphabetic words of 4+ letters (shorter ones have too many one-edit neighbours to help).
EDITS_SQL = """
    SELECT DISTINCT del, word FROM (
        SELECT word, unnest(list_append(list_transform(range(1, length(word) + 1),
            lambda i: left(word, i - 1) || substr(word, i + 1)), word)) AS del
        FROM ({words}) WHERE length(word) >= 4 AND regexp_full_match(word, '[A-Z]+'))
"""


def fill_word_edits(con: duckdb.DuckDBPyConnection) -> None:
    """Rebuild word_edits from word_sounds (every indexed word), sorted for lookup."""
    edits = EDITS_SQL.format(words="SELECT word FROM word_sounds")
    con.execute(f"CREATE OR REPLACE TABLE word_edits AS {edits} ORDER BY del")
    con.execute("CHECKPOINT")


# Lake columns the index reads, per lake table (extract() fetches only these).
NEEDED: dict[str, set[str]] = {
    "party": {"source_id", "party_id", "raw_name", "party_kind", "org_form", "jurisdiction",
              "address_id", "superseded_at"},
    "owner_snapshot": {"source_id", "party_id", "parcel_uid", "observed_on", "superseded_at"},
    "parcel": {"source_id", "parcel_uid", "jurisdiction", "parid_raw", "situs_address_id",
               "land_use_desc", "land_use_code", "zoning", "superseded_at"},
    "parcel_assessment": {"source_id", "parcel_uid", "tax_year", "appraised_total",
                          "assessed_value", "homestead", "valid_from", "superseded_at"},
    "address": {"address_id", "line1", "city", "state", "zip5"},
    "instrument": {"source_id", "instrument_uid", "doc_type", "doc_type_raw", "recorded_on",
                   "principal_amount", "max_secured_amount", "consideration", "executed_on",
                   "superseded_at"},
    "instrument_party": {"source_id", "instrument_uid", "party_id", "role", "superseded_at"},
    "instrument_parcel": {"source_id", "instrument_uid", "parcel_uid", "method", "superseded_at"},
    "instrument_ref": {"source_id", "from_uid", "to_uid", "ref_type", "superseded_at"},
    "court_case": {"source_id", "case_uid", "court_id", "case_number_raw", "case_type",
                   "nature_of_suit", "filed_on", "closed_on", "status", "superseded_at"},
    "case_party": {"source_id", "case_uid", "party_id", "role", "superseded_at"},
    "judgment": {"source_id", "case_uid", "entered_on", "principal", "judgment_type",
                 "superseded_at"},
    "business": {"source_id", "sos_id", "name", "org_form", "status", "formed_on",
                 "superseded_at"},
    "business_role": {"source_id", "sos_id", "party_id", "role", "title", "superseded_at"},
}  # fmt: skip


def extract(source: Any, source_id: str, out: Path, remote: bool = False) -> FileSource:
    """Copy one source's needed lake columns to local Parquet under out/<source_id>/, with
    its own connection, so many sources can be fetched at once while one writer indexes."""
    require_files(source, source_id)
    con = duckdb.connect()
    if remote:
        con.execute("LOAD httpfs")
    dest = out / source_id
    for table in LAKE_TABLES:
        files = source.files(source_id, table)
        if not files:
            continue
        cols = sorted(NEEDED[table] & _columns(con, files))
        (dest / table).mkdir(parents=True, exist_ok=True)
        part = dest / table / "00000.parquet"
        con.execute(f"COPY (SELECT {', '.join(cols)} FROM read_parquet(?, union_by_name = true)) "  # noqa: S608
                    f"TO '{part}' (FORMAT parquet, COMPRESSION zstd)", [files])  # fmt: skip
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "_counts.json").write_text("{}")
    con.close()
    return FileSource(out)


MAX_GONE = 0.02  # share of the indexed sources one build may drop (always at least 5)


def _drop_gone(con: duckdb.DuckDBPyConnection, source: Any, missing: list[str], known: int,
               log: Any) -> None:  # fmt: skip
    """Drop the missing sources whose folder is confirmed gone; say why each other one stays."""
    gone = []
    for sid in missing:
        try:
            if source.gone(sid):
                gone.append(sid)
            else:
                log(f"kept {sid}: still in the lake, but its build could not be read or is "
                    "not finished")  # fmt: skip
        except Exception as exc:  # an error is not an answer
            log(f"kept {sid}: could not tell whether it is gone ({type(exc).__name__})")
    if len(gone) > max(5, MAX_GONE * known):
        log(f"dropped nothing: {len(gone)} of {known} sources look gone at once; is this the "
            f"lake they came from? {', '.join(gone[:5])}, ...")  # fmt: skip
        return
    for sid in gone:
        n = sum(drop_source(con, sid).values())
        log(f"dropped {sid} (no longer in the lake): {n:,} rows; compact stores the leads again")


def build(
    con: duckdb.DuckDBPyConnection,
    source: Any,
    only: Iterable[str] | None = None,
    states: Iterable[str] | None = None,
    force: bool = False,
    log: Any = print,
    workers: int = 1,
    scratch: Path | None = None,
    remote: bool = False,
) -> list[str]:
    """Index every source whose version changed since it was last indexed. A source is dropped
    only when its folder is confirmed gone from the lake: one that could not be read, or whose
    build is not finished, keeps its rows, and so does one whose files are missing. When more
    than MAX_GONE of the sources look gone at once, none is dropped (it is likelier that this is
    not the lake they came from). Returns the ids (re)indexed.

    With workers > 1, sources are first fetched in parallel into scratch (local Parquet of
    the needed columns, deleted once indexed) and then indexed one at a time."""
    import shutil
    from concurrent.futures import ThreadPoolExecutor, as_completed

    want_states = {s.upper() for s in states} if states else None
    available = source.sources(only)
    ids = [s for s in available if want_states is None or _state_of(s) in want_states]
    known = dict(con.execute("SELECT source_id, version FROM sources").fetchall())
    if only is None and want_states is None:
        _drop_gone(con, source, sorted(set(known) - set(available)), len(known), log)
    todo = [(sid, v) for sid in ids
            if (v := source.version(sid)) and (force or known.get(sid) != v)]  # fmt: skip
    done: list[str] = []

    def kept(sid: str, why: Exception) -> None:
        log(f"kept {sid} as it was: {why}" if sid in known else f"skipped {sid}: {why}")

    def index(sid: str, version: str, src: Any) -> None:
        try:
            require_files(src, sid)
        except MissingFilesError as exc:  # before anything is touched: the locators stay too
            return kept(sid, exc)
        drop_locators(con)  # rows move; compact stores them again
        con.execute("BEGIN TRANSACTION")
        try:
            counts = index_source(con, src, sid)
            # back after a drop: the matcher rows that went with it load again
            con.execute("DELETE FROM matcher_runs WHERE state IN (SELECT "
                        "unnest(string_split(states, ',')) FROM dropped_sources "
                        "WHERE source_id = ?)", [sid])  # fmt: skip
            con.execute("DELETE FROM dropped_sources WHERE source_id = ?", [sid])
            con.execute("DELETE FROM sources WHERE source_id = ?", [sid])
            con.execute("INSERT INTO sources VALUES (?, ?, ?, ?, ?)",
                        [sid, _state_of(sid), version, datetime.now(UTC),
                         json.dumps(counts, sort_keys=True)])  # fmt: skip
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        done.append(sid)
        log(f"indexed {sid}: " + ", ".join(f"{k} {v:,}" for k, v in sorted(counts.items())))

    if workers <= 1 or not todo:
        for sid, version in todo:
            index(sid, version, source)
        parcel_crosswalk.apply_to_index(con)  # before anything reads the documents by parcel
        payoff_links.apply_to_index(con)
        return done
    tmp = scratch or Path("data/work/search_index")
    queue = list(todo)
    ahead = 2 * workers  # fetched-but-not-indexed sources kept on disk at most
    with ThreadPoolExecutor(workers) as ex:
        futures: dict[Any, tuple[str, str]] = {}
        while queue or futures:
            while queue and len(futures) < ahead:
                sid, v = queue.pop(0)
                futures[ex.submit(extract, source, sid, tmp, remote)] = (sid, v)
            fut = next(as_completed(futures))
            sid, version = futures.pop(fut)
            try:
                fetched = fut.result()
            except MissingFilesError as exc:
                kept(sid, exc)
                continue
            index(sid, version, fetched)
            shutil.rmtree(tmp / sid, ignore_errors=True)
    done.sort()
    parcel_crosswalk.apply_to_index(con)
    payoff_links.apply_to_index(con)
    return done


SORT_CHUNK_ROWS = 15_000_000  # rows sorted at once while compacting (bounds the sort's spill)


def sort_table(con: duckdb.DuckDBPyConnection, table: str, key: str, work: Path) -> None:
    """Rewrite table sorted by key with little spare disk: write it as sorted Parquet one key
    range at a time (ranges of two-letter key prefixes, about SORT_CHUNK_ROWS rows each, so
    no sort spills much), drop the table, and load it back from the files in order. Peak
    extra disk is one compressed copy, not two uncompressed ones plus the sort's spill."""
    import shutil

    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    prefixes = con.execute(f"SELECT left({key}, 2) AS p, count(*) FROM {table} "  # noqa: S608
                           f"WHERE {key} IS NOT NULL GROUP BY 1 ORDER BY 1").fetchall()  # fmt: skip
    chunks: list[list[str]] = [[]]
    rows = 0
    for prefix, n in prefixes:
        if rows and rows + int(n) > SORT_CHUNK_ROWS:
            chunks.append([])
            rows = 0
        chunks[-1].append(str(prefix))
        rows += int(n)
    conds = [f"left({key}, 2) IN {_in_list(c)}" for c in chunks if c] + [f"{key} IS NULL"]
    files = []
    for i, cond in enumerate(conds):
        f = work / f"{i:04d}.parquet"
        con.execute(f"COPY (SELECT * FROM {table} WHERE {cond} ORDER BY {key}) TO '{f}' "  # noqa: S608
                    "(FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 122880)")  # fmt: skip
        files.append(str(f))
    expected = con.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    got = con.execute("SELECT count(*) FROM read_parquet(?)", [files]).fetchone()
    if expected != got:
        raise RuntimeError(f"sorting {table}: wrote {got} rows of {expected}; table untouched")
    con.execute(f"DROP TABLE {table}")
    con.execute("CHECKPOINT")
    # preserve_insertion_order (the default) keeps the files' order: the table stays sorted.
    con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet(?)", [files])  # noqa: S608
    con.execute("CHECKPOINT")
    shutil.rmtree(work, ignore_errors=True)


def _sort_work(con: duckdb.DuckDBPyConnection) -> Path:
    """Scratch for sort_table, next to the index file (same disk, removed after)."""
    row = con.execute("SELECT path FROM duckdb_databases() "
                      "WHERE database_name = current_database()").fetchone()  # fmt: skip
    return Path(str(row[0])).with_suffix(".sort") if row and row[0] else Path("data/work/sort")


def _in_list(values: list[str]) -> str:
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in values) + ")"


# Row locators: at_<table>_<column> holds, for each row of a table sorted by another key, a
# 32-bit hash of the column and the row's position, sorted by the hash (about 5 bytes a row; a
# second copy of the table sorted by the column takes 5 to 10 times that). by_key() reads the
# positions of a short list of values and names them in the query, so DuckDB opens only the
# blocks those rows are in; the column itself is still compared, so a hash shared by two values
# adds a row to read, never one to the answer. Built by compact and pull (build_locators), and
# dropped as soon as a build writes to the index: row positions move.
LOCATED: tuple[tuple[str, str], ...] = (
    ("names", "party_id"),
    ("names", "address_id"),
    ("owners", "parcel_uid"),
    ("instrument_parties", "instrument_uid"),
    ("instrument_parcels", "instrument_uid"),
    ("parcels", "situs_address_id"),
    ("parcels", "parid_raw"),
    ("business_roles", "sos_id"),
    ("businesses", "sos_id"),
    ("addresses", "street_key"),
    ("addresses", "address_id"),  # sorted by it, but random ids: 50 of them read half the table
)
# An address kept as one unsplit line is found by the start of the line: a locator by its first
# two words, over those rows only (equity.search.address_search).
UNSPLIT = ("addresses", "unsplit")
_UNSPLIT_KEY = "array_to_string(string_split(street_key, ' ')[1:2], ' ')"
_LOCATE_SQL = {UNSPLIT: (_UNSPLIT_KEY, "zip5 IS NULL AND city IS NULL AND street_key IS NOT NULL")}
LOCATOR_MAX = 20_000  # more positions than this and a scan is as fast
_PROBE = "hash('equity')::VARCHAR"  # DuckDB may change its hash: then the locators are not used


def _tables(con: duckdb.DuckDBPyConnection) -> set[str]:
    return {str(r[0]) for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}


def build_locators(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None) -> int:
    """(Re)build the row locators (LOCATED). Returns how many."""
    drop_locators(con)
    con.execute("CREATE TABLE locators (tbl VARCHAR, col VARCHAR, rows BIGINT, probe VARCHAR)")
    for table, col in (*LOCATED, *_LOCATE_SQL):
        key, where = _LOCATE_SQL.get((table, col), (col, f"{col} IS NOT NULL"))
        con.execute(f"""
            CREATE TABLE at_{table}_{col} AS
            SELECT (hash({key}) >> 32)::UINTEGER AS h, rowid::UINTEGER AS pos
            FROM {table} WHERE {where} ORDER BY h, pos""")  # noqa: S608  # fmt: skip
        con.execute(f"INSERT INTO locators SELECT ?, ?, count(*), {_PROBE} FROM {table}",  # noqa: S608
                    [table, col])  # fmt: skip
        con.execute("CHECKPOINT")
        log(f"located {table} by {col}")
    _store_unlinked(con)
    log("listed the sources that name someone outside their documents and cases")
    return len(LOCATED) + len(_LOCATE_SQL)


UNLINKED = ("names", "unlinked")


def _store_unlinked(con: duckdb.DuckDBPyConnection) -> None:
    """at_names_unlinked: the sources with a name (governments aside) that is on none of their
    documents and cases, so equity.opportunities does not read every name to find that out.
    Compared a part at a time: all names at once do not fit the memory."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _unlinked AS SELECT DISTINCT source_id FROM names
        WHERE source_id NOT IN (SELECT source_id FROM instrument_parties
                                UNION SELECT source_id FROM case_parties)""")
    row = con.execute("SELECT count(*) FROM names").fetchone()
    parts = 1 + (int(row[0]) if row else 0) // 30_000_000
    for i in range(parts):
        mine = f"hash(party_id) % {parts} = {i}"
        con.execute(f"""
            INSERT INTO _unlinked SELECT DISTINCT source_id FROM names n
            WHERE {mine} AND name_flag IS DISTINCT FROM 'government'
              AND source_id NOT IN (SELECT source_id FROM _unlinked)
              AND NOT EXISTS (SELECT 1 FROM (SELECT source_id, party_id FROM instrument_parties
                                             WHERE {mine}) d
                              WHERE d.source_id = n.source_id AND d.party_id = n.party_id)
              AND NOT EXISTS (SELECT 1 FROM (SELECT source_id, party_id FROM case_parties
                                             WHERE {mine}) d
                              WHERE d.source_id = n.source_id AND d.party_id = n.party_id)""")  # noqa: S608
    con.execute("CREATE TABLE at_names_unlinked AS SELECT DISTINCT source_id FROM _unlinked")
    con.execute(f"INSERT INTO locators SELECT ?, ?, count(*), {_PROBE} FROM names", [*UNLINKED])  # noqa: S608
    con.execute("DROP TABLE _unlinked")
    con.execute("CHECKPOINT")


def _located(con: duckdb.DuckDBPyConnection, table: str, col: str) -> bool:
    """Whether the index has this locator and it fits the table as it is."""
    if "locators" not in _tables(con):
        return False
    fits = con.execute(f"""
        SELECT probe = {_PROBE} AND rows = (SELECT count(*) FROM {table})
        FROM locators WHERE tbl = ? AND col = ?""", [table, col]).fetchone()  # noqa: S608  # fmt: skip
    return fits is not None and bool(fits[0])


def unlinked_sources(con: duckdb.DuckDBPyConnection) -> set[str] | None:
    """The sources that name someone outside their documents and cases (_store_unlinked), or
    None when the index does not say."""
    if not _located(con, *UNLINKED):
        return None
    return {str(r[0]) for r in con.execute("SELECT source_id FROM at_names_unlinked").fetchall()}


def drop_locators(con: duckdb.DuckDBPyConnection) -> None:
    """Drop every locator: called before anything writes to the located tables."""
    if "locators" in _tables(con):
        for table, col in con.execute("SELECT tbl, col FROM locators").fetchall():
            con.execute(f"DROP TABLE IF EXISTS at_{table}_{col}")
        con.execute("DROP TABLE locators")
    for table, col in (*LOCATED, *_LOCATE_SQL, UNLINKED):  # a build of them that was cut off
        con.execute(f"DROP TABLE IF EXISTS at_{table}_{col}")


def positions(con: duckdb.DuckDBPyConnection, table: str, col: str,
              keys: list[str]) -> list[int] | None:  # fmt: skip
    """The rows of table whose col may be one of keys (a 32-bit hash finds them: check the
    value too), or None when the index has no locator that fits the table as it is, or it
    finds more than LOCATOR_MAX."""
    if not keys or not _located(con, table, col):
        return None
    hashes = con.execute("SELECT DISTINCT (hash(v) >> 32)::UINTEGER FROM unnest(?::VARCHAR[]) t(v)",
                         [keys]).fetchall()  # fmt: skip
    at = con.execute(f"SELECT pos FROM at_{table}_{col} "  # noqa: S608
                     f"WHERE h IN ({', '.join(str(h[0]) for h in hashes)}) ORDER BY pos "
                     f"LIMIT {LOCATOR_MAX + 1}").fetchall()  # fmt: skip
    return None if len(at) > LOCATOR_MAX else [int(r[0]) for r in at]


def by_key(con: duckdb.DuckDBPyConnection, table: str, col: str, values: Iterable[str | None],
           alias: str = "") -> str:  # fmt: skip
    """The SQL condition "col is one of values" on table (named alias in the query), with the
    rows' positions when the index has a locator for them (positions)."""
    dot = f"{alias}." if alias else ""
    keys = sorted({v for v in values if v is not None})
    plain = f"{dot}{col} IN {_in_list(keys) if keys else '(NULL)'}"
    at = positions(con, table, col, keys)
    if at is None:
        return plain
    return f"({dot}rowid IN ({', '.join(map(str, at)) or 'NULL'}) AND {plain})"


# Debt document types (equity.search.DEBT_TYPES; kept here so the index does not import search).
DEBT_TYPES = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT", "EXECUTION", "LIS_PENDENS",
              "MECHANICS_LIEN", "STATUTORY_LIEN", "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL",
              "COURT_ORDER")  # fmt: skip
# senior_items (judgments_ranked, court_judgments): what is ahead of a judgment on its parcel,
# one item per line, labelled by kind so each can be seen separately:
#   mortgage                 an open MORTGAGE or DEED_OF_TRUST recorded on or before it
#   tax_lien                 an open TAX_LIEN_STATE, whatever its date (senior by statute)
#   recorded_debt            another open debt document recorded on or before it
#   delinquent_property_tax  a tax delinquency listing on the parcel (tax_delinquencies): its
#                            certificate, status as printed and first-seen date; the listings
#                            print no amount, so it adds to senior_unknown (never a computed
#                            amount, interest or penalty) and equity behind the lien stays
#                            unknown, as in the stack (equity.forensic.priority_stack)
# Code liens (STATUTORY_LIEN) keep their recording date's place: no approved rule in
# config/rules.yaml puts them ahead of earlier liens (docs/search.md, "Net equity").
SENIOR_KIND_SQL = ("CASE WHEN m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST') THEN 'mortgage' "
                   "WHEN m.doc_type = 'TAX_LIEN_STATE' THEN 'tax_lien' "
                   "ELSE 'recorded_debt' END")  # fmt: skip
SENIOR_ITEMS_SQL = ("list({'ref': ref, 'kind': kind, 'doc_type': doc_type, "
                    "'recorded_on': recorded_on, 'observed_on': observed_on, "
                    "'status_raw': status_raw, 'amount': amount} "
                    "ORDER BY recorded_on NULLS LAST, ref)")  # fmt: skip
# One ranked row per debtor_owner_candidates row: the identity grade by the matcher's rules
# (the same order as equity.search.grade_pair, best pair wins), net equity over the owned
# parcels, homestead, bankruptcy, transfers after the debt, and the debt's age. Ranked by
# grade, then known net equity, then debt amount: an ordering of facts, not a score.
# The parcels, value, equity, homestead and owner-occupied columns count only the graded
# owners (graded_owner_refs): the owner records whose own pair with the debtor reaches the
# lead's grade. For a name-only lead that is every same-name owner, and parcels and
# parcel_value stay the state-wide sum. Every same-name owner in the state stays in
# owner_refs, parcel_uids, same_name_parcels and same_name_parcel_value. Transfers and liens
# on owned parcels still look at every same-name owner: they are warnings, not value.
# The lists of refs stop at 20 records; every count, sum and grade reads all of them
# (_lead_debtors and _lead_owners, filled by _lead_records).
LEADS_SQL = """
WITH c AS (  -- one state (and name bucket) at a time; lead ids are global (every state)
    SELECT * FROM (SELECT row_number() OVER (ORDER BY state, name_key) AS lead_id, *
                   FROM debtor_owner_candidates)
    WHERE state = $state AND hash(name_key) % $buckets = $bucket
), dp AS (
    SELECT c.lead_id, x.src, x.pid FROM c JOIN _lead_debtors x USING (state, name_key)
), op AS (
    SELECT c.lead_id, x.src, x.pid FROM c JOIN _lead_owners x USING (state, name_key)
), owned AS (
    SELECT DISTINCT op.lead_id, op.src, op.pid, o.parcel_uid
    FROM op JOIN owners o ON o.source_id = op.src AND o.party_id = op.pid
), lien_o AS (  -- A lien_names_parcel: a debt the debtor owes, recorded against a parcel the
    -- owner record holds (search.grade_pair's roles and types: a deed the debtor gave away
    -- names the new owner)
    SELECT DISTINCT owned.lead_id, owned.src, owned.pid FROM dp
    JOIN instrument_parties ip ON ip.source_id = dp.src AND ip.party_id = dp.pid
         AND ip.role IN ('debtor', 'borrower', 'grantor', 'defendant')
    JOIN instruments i ON i.source_id = ip.source_id AND i.instrument_uid = ip.instrument_uid
         AND i.doc_type IN (__DEBT__, 'MORTGAGE', 'DEED_OF_TRUST')
    JOIN instrument_parcels x ON x.source_id = ip.source_id AND x.instrument_uid = ip.instrument_uid
    JOIN owned ON owned.lead_id = dp.lead_id AND owned.parcel_uid = x.parcel_uid
), lien AS (
    SELECT DISTINCT lead_id FROM lien_o
), lien_docs AS (  -- the debtor's own open debt documents recorded against owned parcels
    SELECT DISTINCT dp.lead_id, x.parcel_uid, i.source_id, i.instrument_uid, i.recorded_on
    FROM dp
    JOIN instrument_parties ip ON ip.source_id = dp.src AND ip.party_id = dp.pid
    JOIN instruments i ON i.source_id = ip.source_id AND i.instrument_uid = ip.instrument_uid
    JOIN instrument_parcels x ON x.source_id = i.source_id AND x.instrument_uid = i.instrument_uid
    JOIN owned ON owned.lead_id = dp.lead_id AND owned.parcel_uid = x.parcel_uid
    WHERE i.doc_type IN (__DEBT__) AND i.recorded_on IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
                      AND r.to_uid = i.instrument_uid
                      AND r.ref_type IN ('releases', 'satisfies_judgment'))
      AND coalesce(i.doc_type_raw, '') NOT LIKE '%(satisfied)'  -- marked paid
), senior AS (  -- open encumbrances ahead of it: recorded earlier, or a tax lien
    SELECT ld.lead_id, ld.parcel_uid, ld.instrument_uid,
           sum(CASE WHEN oi.instrument_uid IS NULL THEN m.amount END) AS known,
           count(*) FILTER (WHERE m.amount IS NULL OR oi.instrument_uid IS NOT NULL) AS unknown
    FROM lien_docs ld
    JOIN instrument_parcels mx ON mx.parcel_uid = ld.parcel_uid
    JOIN instruments m ON m.source_id = mx.source_id AND m.instrument_uid = mx.instrument_uid
    LEFT JOIN other_interest_lots oi ON oi.parcel_uid = mx.parcel_uid
         AND oi.source_id = m.source_id AND oi.instrument_uid = m.instrument_uid
    WHERE m.instrument_uid <> ld.instrument_uid
      AND oi.holder_known IS NOT true  -- a loan on someone else's lot (other_interest)
      AND ((m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', __DEBT__)
            AND m.recorded_on <= ld.recorded_on)  -- same day: order unknown, count it senior
           OR m.doc_type = 'TAX_LIEN_STATE')  -- property and state tax liens: senior by statute
      AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = m.source_id
                      AND r.to_uid = m.instrument_uid
                      AND r.ref_type IN ('releases', 'satisfies_judgment'))
      AND coalesce(m.doc_type_raw, '') NOT LIKE '%(satisfied)'  -- marked paid
    GROUP BY ALL
), dtax AS (  -- owned parcels listed delinquent for property tax (no amount printed)
    SELECT DISTINCT t.parcel_uid FROM tax_delinquencies t
    WHERE t.parcel_uid IN (SELECT parcel_uid FROM owned)
      AND t.source_id NOT IN (SELECT source_id FROM restricted_sources)
), behind AS (  -- the best lien's equity behind it, net of only what is senior
    SELECT ld.lead_id, count(DISTINCT ld.instrument_uid) AS liens_on_owned_parcels,
           -- only where the county's mortgages are in the index: elsewhere unknown, not gross;
           -- delinquent property tax is ahead at an unknown amount: unknown too
           max(CASE WHEN coalesce(s.unknown, 0) = 0 AND dt.parcel_uid IS NULL
                     AND left(ld.parcel_uid, 5) IN (SELECT fips FROM recorder_counties
                           ANTI JOIN unjoined_recorders USING (fips))
                    THEN pv.value - coalesce(s.known, 0) END) AS equity_behind_lien
    FROM lien_docs ld
    LEFT JOIN senior s USING (lead_id, parcel_uid, instrument_uid)
    LEFT JOIN dtax dt ON dt.parcel_uid = ld.parcel_uid
    LEFT JOIN (SELECT parcel_uid, max(coalesce(appraised_total, assessed_value)) AS value
               FROM parcel_values WHERE parcel_uid IN (SELECT parcel_uid FROM lien_docs)
               GROUP BY parcel_uid) pv USING (parcel_uid)
    GROUP BY ld.lead_id
), dopen AS (  -- the debtor's debts that no recorded release or satisfaction points at
    SELECT lead_id, count(*) AS open_debts, sum(amount) AS open_debt_amount FROM (
    SELECT DISTINCT dp.lead_id, i.source_id, i.instrument_uid, i.amount
    FROM dp
    JOIN instrument_parties ip ON ip.source_id = dp.src AND ip.party_id = dp.pid
         AND ip.role IN ('debtor', 'borrower', 'grantor')
    JOIN instruments i ON i.source_id = ip.source_id AND i.instrument_uid = ip.instrument_uid
    WHERE i.doc_type IN (__DEBT__)
      AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
                      AND r.to_uid = i.instrument_uid
                      AND r.ref_type IN ('releases', 'satisfies_judgment'))
      AND coalesce(i.doc_type_raw, '') NOT LIKE '%(satisfied)')  -- marked paid
    GROUP BY lead_id
), mm_o AS (  -- the matcher's pairs, by owner record
    SELECT DISTINCT dp.lead_id, op.src, op.pid, m.decision = 'auto' AS auto
    FROM dp JOIN m_matches m ON m.debtor_party_id = dp.pid
    JOIN op ON op.lead_id = dp.lead_id AND op.pid = m.owner_party_id
), mm AS (
    SELECT lead_id, bool_or(auto) AS auto, bool_or(NOT auto) AS review FROM mm_o GROUP BY lead_id
), dn AS (
    SELECT dp.lead_id, n.address_id, a.zip5, name_suffix(n.raw_name) AS sfx
    FROM dp JOIN names n ON n.source_id = dp.src AND n.party_id = dp.pid
    LEFT JOIN addresses a ON a.address_id = n.address_id
), oaddr AS (  -- owners' mailing addresses and owned parcels' property addresses
    SELECT op.lead_id, op.src, op.pid, n.address_id, name_suffix(n.raw_name) AS sfx
    FROM op JOIN names n ON n.source_id = op.src AND n.party_id = op.pid
    WHERE n.address_id IS NOT NULL
    UNION
    SELECT owned.lead_id, owned.src, owned.pid, p.situs_address_id, name_suffix(n.raw_name)
    FROM owned
    JOIN parcels p ON p.source_id = owned.src AND p.parcel_uid = owned.parcel_uid
    JOIN names n ON n.source_id = owned.src AND n.party_id = owned.pid
    WHERE p.situs_address_id IS NOT NULL
), addr_o AS (  -- a JR and a SR at one address are two people: conflicting suffixes never pair
    -- (one row per debtor address, not per debtor record: a name can have thousands at one)
    SELECT DISTINCT dn.lead_id, oaddr.src, oaddr.pid
    FROM (SELECT DISTINCT lead_id, address_id, sfx FROM dn) dn
    JOIN oaddr USING (lead_id, address_id)
    WHERE dn.sfx IS NULL OR oaddr.sfx IS NULL OR dn.sfx = oaddr.sfx
), osfx AS (
    SELECT DISTINCT op.lead_id, name_suffix(n.raw_name) AS sfx
    FROM op JOIN names n ON n.source_id = op.src AND n.party_id = op.pid
), fits AS (  -- a debtor and an owner record that can be one person by their suffixes
    SELECT DISTINCT d.lead_id FROM (SELECT DISTINCT lead_id, sfx FROM dn) d
    JOIN osfx USING (lead_id)
    WHERE d.sfx IS NULL OR osfx.sfx IS NULL OR d.sfx = osfx.sfx
), addr AS (
    SELECT DISTINCT lead_id FROM addr_o
), ozip AS (
    SELECT DISTINCT oaddr.lead_id, oaddr.src, oaddr.pid, a.zip5, oaddr.sfx
    FROM oaddr JOIN addresses a USING (address_id)
    WHERE a.zip5 IS NOT NULL
), zip_o AS (
    SELECT DISTINCT dn.lead_id, ozip.src, ozip.pid
    FROM (SELECT DISTINCT lead_id, zip5, sfx FROM dn) dn JOIN ozip USING (lead_id, zip5)
    WHERE dn.sfx IS NULL OR ozip.sfx IS NULL OR dn.sfx = ozip.sfx
), zip AS (
    SELECT DISTINCT lead_id FROM zip_o
), og AS (  -- each owner record's own grade against the lead's debtor records, by the rules above
    SELECT lead_id, src, pid, min(g) AS g FROM (
        SELECT lead_id, src, pid, 'A' AS g FROM lien_o
        UNION ALL SELECT lead_id, src, pid, CASE WHEN auto THEN 'A' WHEN NOT auto THEN 'B' END
                  FROM mm_o
        UNION ALL SELECT lead_id, src, pid, 'A' FROM addr_o
        UNION ALL SELECT lead_id, src, pid, 'B' FROM zip_o
        UNION ALL SELECT lead_id, src, pid, 'C' FROM op)
    GROUP BY lead_id, src, pid
), mo AS (  -- the graded owner records: those whose own grade is the lead's. Same-name owners
    -- graded lower are other people until shown otherwise: their parcels are not counted
    SELECT lead_id, src, pid, g FROM og QUALIFY g = min(g) OVER (PARTITION BY lead_id)
), mowned AS (
    SELECT owned.* FROM owned JOIN (SELECT lead_id, src, pid FROM mo) USING (lead_id, src, pid)
), lp AS (  -- each graded owner's parcel once per lead, however many owner records list it
    SELECT DISTINCT lead_id, parcel_uid FROM mowned
), mval AS (  -- their value: one per parcel, as debtor_owner_candidates counts it
    SELECT lp.lead_id, count(*) AS parcels, sum(pv.value) AS parcel_value
    FROM lp LEFT JOIN (
        SELECT parcel_uid, max(coalesce(appraised_total, assessed_value)) AS value
        FROM parcel_values WHERE parcel_uid IN (SELECT parcel_uid FROM lp) GROUP BY parcel_uid
    ) pv USING (parcel_uid)
    GROUP BY lp.lead_id
), graded AS (
    SELECT lead_id, list(DISTINCT src || ':' || pid ORDER BY src || ':' || pid)[1:20]
             AS graded_owner_refs
    FROM mo GROUP BY lead_id
), gparcels AS (
    SELECT lead_id, list(parcel_uid ORDER BY parcel_uid)[1:20] AS graded_parcels
    FROM lp GROUP BY lead_id
), eq AS (
    SELECT lp.lead_id, count(*) AS owned_parcels,
           count(pe.equity_est) AS equity_known,
           sum(pe.equity_est) AS net_equity_known,
           sum(pe.open_principal) AS open_mortgage_principal,
           count(dtax.parcel_uid) AS tax_delinquent_parcels  -- shown, never netted
    FROM lp LEFT JOIN parcel_equity pe USING (parcel_uid)
    LEFT JOIN dtax USING (parcel_uid)
    GROUP BY lp.lead_id
), hv AS (  -- the graded owners' parcels
    SELECT mowned.lead_id, bool_or(v.homestead) AS homestead_any,
           max(v.tax_year) AS value_tax_year
    FROM mowned
    JOIN parcel_values v ON v.source_id = mowned.src AND v.parcel_uid = mowned.parcel_uid
    GROUP BY mowned.lead_id
), occ AS (  -- a graded owner record mailed at its parcel's own address (owner-occupied)
    SELECT mowned.lead_id, bool_or(oa.address_id = sa.address_id OR (oa.zip5 = sa.zip5
           AND street_norm(oa.line1) = street_norm(sa.line1))) AS owner_occupied_any
    FROM mowned
    JOIN names n ON n.source_id = mowned.src AND n.party_id = mowned.pid
    JOIN addresses oa ON oa.address_id = n.address_id
    JOIN parcels p ON p.source_id = mowned.src AND p.parcel_uid = mowned.parcel_uid
    JOIN addresses sa ON sa.address_id = p.situs_address_id
    GROUP BY mowned.lead_id
), xfer AS (  -- deeds recorded against an owned parcel after the first debt
    SELECT owned.lead_id, count(DISTINCT i.instrument_uid) AS deeds_after_debt,
           max(i.recorded_on) AS last_deed_on
    FROM owned JOIN c USING (lead_id)
    JOIN instrument_parcels x ON x.parcel_uid = owned.parcel_uid
    JOIN instruments i ON i.source_id = x.source_id AND i.instrument_uid = x.instrument_uid
    WHERE i.doc_type = 'DEED' AND i.recorded_on > c.first_debt_on
      AND EXISTS (SELECT 1 FROM instrument_parties g JOIN names gn USING (source_id, party_id)
                  WHERE g.source_id = i.source_id AND g.instrument_uid = i.instrument_uid
                    AND g.role = 'grantor' AND gn.name_key = c.name_key)  -- out, not in
    GROUP BY owned.lead_id
), bk AS (  -- the matcher's bankruptcy flags on a debtor record
    SELECT dp.lead_id, list(DISTINCT trim(coalesce(b.chapter, '') || ' ' || coalesce(b.status, '')))
             AS flags
    FROM dp JOIN m_bankruptcy_flags b ON b.debtor_party_id = dp.pid
    GROUP BY dp.lead_id
), gate AS (  -- equity.matching.gate on the debtor records: eligible rows, else why not
    SELECT dp.lead_id, bool_or(g.eligible) AS gate_eligible,
           list_sort(list_distinct(flatten(list(g.blocks)))) AS gate_blocks
    FROM dp JOIN m_action_gate g ON g.debtor_party_id = dp.pid
    GROUP BY dp.lead_id
), dead AS (  -- equity.matching.deaths: a debtor record's name on a death list
    SELECT dp.lead_id, min(f.death_date) AS death_date
    FROM dp JOIN m_death_flags f ON f.debtor_party_id = dp.pid
    GROUP BY dp.lead_id
), bkname AS (  -- the same name on a bankruptcy case in the state (a lead, not a match)
    SELECT c.lead_id, b.cases, b.last_petition_on, b.any_discharge
    FROM c JOIN _bk_same b ON b.state = c.state AND b.name_key = c.name_key
)
SELECT c.lead_id, c.state, c.debtor_name, c.name_key,
       CASE WHEN lien.lead_id IS NOT NULL OR mm.auto OR addr.lead_id IS NOT NULL THEN 'A'
            WHEN mm.review OR zip.lead_id IS NOT NULL THEN 'B'
            WHEN fits.lead_id IS NULL THEN 'reject'  -- a JR's debt and a SR's parcel
            ELSE 'C' END AS grade,
       CASE WHEN lien.lead_id IS NOT NULL THEN 'lien_names_parcel'
            WHEN mm.auto THEN 'matcher_auto'
            WHEN addr.lead_id IS NOT NULL THEN 'name_address'
            WHEN mm.review THEN 'matcher_review'
            WHEN zip.lead_id IS NOT NULL THEN 'name_zip'
            WHEN fits.lead_id IS NULL THEN 'suffix_conflict'
            ELSE 'name_only' END AS grade_rule,
       c.debts, c.debt_amount, coalesce(dopen.open_debts, 0) AS open_debts,
       dopen.open_debt_amount, c.doc_types, c.first_debt_on, c.last_debt_on,
       date_diff('day', c.first_debt_on, current_date) AS first_debt_age_days,
       date_diff('day', c.last_debt_on, current_date) AS last_debt_age_days,
       -- every graded owner record's parcels (name-only: every same-name owner is graded alike)
       coalesce(mval.parcels, 0) AS parcels, mval.parcel_value,
       hv.value_tax_year,
       coalesce(eq.owned_parcels, 0) AS owned_parcels,
       eq.equity_known AS parcels_with_net_equity, eq.net_equity_known,
       eq.open_mortgage_principal, coalesce(eq.tax_delinquent_parcels, 0)
         AS tax_delinquent_parcels, coalesce(behind.liens_on_owned_parcels, 0)
         AS liens_on_owned_parcels, behind.equity_behind_lien,
       coalesce(hv.homestead_any, false) AS homestead_any,
       coalesce(occ.owner_occupied_any, false) AS owner_occupied_any,
       coalesce(xfer.deeds_after_debt, 0) AS deeds_after_debt, xfer.last_deed_on,
       bk.flags AS matcher_bankruptcy, coalesce(bkname.cases, 0) AS same_name_bankruptcies,
       bkname.last_petition_on AS same_name_last_petition_on,
       bkname.any_discharge AS same_name_any_discharge,
       gate.gate_eligible, gate.gate_blocks, dead.lead_id IS NOT NULL AS deceased_flag,
       dead.death_date, c.matcher_auto_debtors, c.matcher_rules, c.debtor_refs,
       -- the lists stop at 20: the graded owners and their parcels first, so that what the
       -- grade rests on is always among them
       (coalesce(graded.graded_owner_refs, []) || list_filter(c.owner_refs,
           lambda x: NOT list_contains(coalesce(graded.graded_owner_refs, []), x)))[1:20]
         AS owner_refs,
       (coalesce(gparcels.graded_parcels, []) || list_filter(c.parcel_uids,
           lambda x: NOT list_contains(coalesce(gparcels.graded_parcels, []), x)))[1:20]
         AS parcel_uids,
       -- every same-name owner in the state, as debtor_owner_candidates sums them (a lead)
       c.parcels AS same_name_parcels, c.parcel_value AS same_name_parcel_value,
       graded.graded_owner_refs
FROM c
LEFT JOIN lien USING (lead_id) LEFT JOIN mm USING (lead_id) LEFT JOIN addr USING (lead_id)
LEFT JOIN zip USING (lead_id) LEFT JOIN eq USING (lead_id) LEFT JOIN hv USING (lead_id)
LEFT JOIN xfer USING (lead_id)
LEFT JOIN bk USING (lead_id) LEFT JOIN bkname USING (lead_id) LEFT JOIN behind USING (lead_id)
LEFT JOIN occ USING (lead_id) LEFT JOIN dopen USING (lead_id)
LEFT JOIN gate USING (lead_id) LEFT JOIN dead USING (lead_id) LEFT JOIN fits USING (lead_id)
LEFT JOIN mval USING (lead_id) LEFT JOIN graded USING (lead_id)
LEFT JOIN gparcels USING (lead_id)
ORDER BY state, grade, coalesce(equity_behind_lien, net_equity_known) DESC NULLS LAST,
         debt_amount DESC NULLS LAST
""".replace("__DEBT__", ", ".join(f"'{t}'" for t in DEBT_TYPES))


# One row per open judgment document of a graded (A/B) lead, with what a buyer asks: who holds
# it and of what kind, how old and how long it stays enforceable (confirmed sol.yaml limits
# only), whether it is recorded against a parcel the debtor owns, what is senior to it on
# that parcel (itemized), the value behind it and its basis and year, the equity behind it,
# and the lead's homestead, transfer, bankruptcy, gate and death facts. Built per state from
# leads ($state); _j_kinds (source_id -> kind, creditor class) and _j_sol (state -> years)
# are filled by store_judgments. Restricted kinds and released judgments are left out.
JUDGMENTS_SQL = """
WITH l AS (SELECT * FROM leads WHERE state = $state AND grade IN ('A', 'B')
           AND hash(name_key) % $buckets = $bucket),
dp AS (
    SELECT l.lead_id, x.src, x.pid FROM l JOIN _lead_debtors x USING (state, name_key)
), op AS (
    SELECT l.lead_id, x.src, x.pid FROM l JOIN _lead_owners x USING (state, name_key)
), owned_by AS (
    SELECT DISTINCT op.lead_id, op.src, op.pid, o.parcel_uid
    FROM op JOIN owners o ON o.source_id = op.src AND o.party_id = op.pid
), owned AS (
    SELECT DISTINCT lead_id, parcel_uid FROM owned_by
), j AS (  -- the debtor records' open judgment documents
    SELECT DISTINCT dp.lead_id, dp.src || ':' || dp.pid AS debtor_ref, i.source_id,
           i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on, i.amount
    FROM dp
    JOIN instrument_parties ip ON ip.source_id = dp.src AND ip.party_id = dp.pid
         AND ip.role IN ('debtor', 'borrower', 'grantor')
    JOIN instruments i ON i.source_id = ip.source_id AND i.instrument_uid = ip.instrument_uid
    WHERE i.doc_type IN ('JUDGMENT_LIEN', 'ABSTRACT_OF_JUDGMENT', 'EXECUTION')
      AND i.source_id NOT IN (SELECT source_id FROM restricted_sources)
      AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
                      AND r.to_uid = i.instrument_uid
                      AND r.ref_type IN ('releases', 'satisfies_judgment'))
      AND coalesce(i.doc_type_raw, '') NOT LIKE '%(satisfied)'  -- marked paid
), jd AS (  -- one row per document (a document naming two of a lead's records once)
    SELECT lead_id, source_id, instrument_uid, any_value(doc_type) AS doc_type,
           any_value(doc_type_raw) AS doc_type_raw, any_value(recorded_on) AS recorded_on,
           any_value(amount) AS amount, min(debtor_ref) AS debtor_ref
    FROM j GROUP BY lead_id, source_id, instrument_uid
), on_parcel AS (  -- the owned parcel the judgment is recorded against (grade A for it)
    SELECT jd.lead_id, jd.instrument_uid, min(x.parcel_uid) AS parcel_uid
    FROM jd JOIN instrument_parcels x
      ON x.source_id = jd.source_id AND x.instrument_uid = jd.instrument_uid
    JOIN owned ON owned.lead_id = jd.lead_id AND owned.parcel_uid = x.parcel_uid
    GROUP BY ALL
), rec_on_parcel AS (  -- debtor records with some judgment on an owned parcel
    SELECT DISTINCT jd.lead_id, jd.debtor_ref FROM jd JOIN on_parcel USING (lead_id, instrument_uid)
), rec AS (  -- each judgment's own debtor record, graded on its own evidence below (a lead
             -- pools every record of a name in the state: its grade may come from another one)
    SELECT DISTINCT lead_id, debtor_ref, split_part(debtor_ref, ':', 1) AS src,
           debtor_ref[length(split_part(debtor_ref, ':', 1)) + 2:] AS pid
    FROM jd
), rdn AS (
    SELECT rec.lead_id, rec.debtor_ref, n.address_id, a.zip5, name_suffix(n.raw_name) AS sfx
    FROM rec JOIN names n ON n.source_id = rec.src AND n.party_id = rec.pid
    LEFT JOIN addresses a ON a.address_id = n.address_id
), oaddr AS (  -- owners' mailing addresses and owned parcels' property addresses (as leads)
    SELECT op.lead_id, n.address_id, name_suffix(n.raw_name) AS sfx
    FROM op JOIN names n ON n.source_id = op.src AND n.party_id = op.pid
    WHERE n.address_id IS NOT NULL
    UNION
    SELECT ob.lead_id, p.situs_address_id, name_suffix(n.raw_name) FROM owned_by ob
    JOIN parcels p ON p.source_id = ob.src AND p.parcel_uid = ob.parcel_uid
    JOIN names n ON n.source_id = ob.src AND n.party_id = ob.pid
    WHERE p.situs_address_id IS NOT NULL
), raddr AS (  -- this record's address is an owner's mailing or property address
    SELECT DISTINCT rdn.lead_id, rdn.debtor_ref FROM rdn JOIN oaddr USING (lead_id, address_id)
    WHERE rdn.sfx IS NULL OR oaddr.sfx IS NULL OR rdn.sfx = oaddr.sfx
), ozip AS (
    SELECT DISTINCT oaddr.lead_id, a.zip5, oaddr.sfx
    FROM oaddr JOIN addresses a USING (address_id) WHERE a.zip5 IS NOT NULL
), rzip AS (  -- this record's ZIP is an owner address's ZIP
    SELECT DISTINCT rdn.lead_id, rdn.debtor_ref FROM rdn JOIN ozip USING (lead_id, zip5)
    WHERE rdn.sfx IS NULL OR ozip.sfx IS NULL OR rdn.sfx = ozip.sfx
), rmm AS (  -- the matcher's decisions pairing this record with an owner of the lead
    SELECT rec.lead_id, rec.debtor_ref, bool_or(m.decision = 'auto') AS auto,
           bool_or(m.decision <> 'auto') AS review
    FROM rec JOIN m_matches m ON m.debtor_party_id = rec.pid
    JOIN op ON op.lead_id = rec.lead_id AND op.pid = m.owner_party_id
    GROUP BY ALL
), senior_rows AS (  -- open encumbrances ahead of it on that parcel (same rules as leads)
    SELECT p.lead_id, p.instrument_uid, m.source_id || ':' || m.instrument_uid AS ref,
           __SENIOR_KIND__ AS kind, m.doc_type, m.recorded_on,
           CAST(NULL AS DATE) AS observed_on, CAST(NULL AS VARCHAR) AS status_raw,
           CASE WHEN oi.instrument_uid IS NULL THEN m.amount END AS amount
    FROM on_parcel p JOIN jd USING (lead_id, instrument_uid)
    JOIN instrument_parcels mx ON mx.parcel_uid = p.parcel_uid
    JOIN instruments m ON m.source_id = mx.source_id AND m.instrument_uid = mx.instrument_uid
    LEFT JOIN other_interest_lots oi ON oi.parcel_uid = mx.parcel_uid
         AND oi.source_id = m.source_id AND oi.instrument_uid = m.instrument_uid
    WHERE m.instrument_uid <> p.instrument_uid
      AND oi.holder_known IS NOT true  -- a loan on someone else's lot (other_interest)
      AND ((m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', __DEBT__)
            AND m.recorded_on <= jd.recorded_on)
           OR m.doc_type = 'TAX_LIEN_STATE')
      AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = m.source_id
                      AND r.to_uid = m.instrument_uid
                      AND r.ref_type IN ('releases', 'satisfies_judgment'))
      AND coalesce(m.doc_type_raw, '') NOT LIKE '%(satisfied)'  -- marked paid
    UNION ALL  -- property tax listed delinquent on the parcel (no amount printed)
    SELECT DISTINCT p.lead_id, p.instrument_uid, t.source_id || ':' || t.certificate_no,
           'delinquent_property_tax', CAST(NULL AS VARCHAR), CAST(NULL AS DATE), t.observed_on,
           t.status_raw, CAST(NULL AS DOUBLE)
    FROM on_parcel p JOIN tax_delinquencies t ON t.parcel_uid = p.parcel_uid
    WHERE t.source_id NOT IN (SELECT source_id FROM restricted_sources)
), senior AS (
    SELECT lead_id, instrument_uid, __SENIOR_ITEMS__ AS items,
           sum(amount) AS known, count(*) FILTER (WHERE amount IS NULL) AS unknown
    FROM senior_rows GROUP BY ALL
), pv AS (  -- the parcel's latest value: appraised, else assessed, with its year
    SELECT parcel_uid,
           arg_max(coalesce(appraised_total, assessed_value), tax_year) AS value,
           arg_max(CASE WHEN appraised_total IS NOT NULL THEN 'appraised'
                        WHEN assessed_value IS NOT NULL THEN 'assessed' END, tax_year)
             AS value_basis,
           max(tax_year) AS value_tax_year, bool_or(homestead) AS homestead
    FROM parcel_values WHERE parcel_uid IN (SELECT parcel_uid FROM on_parcel)
    GROUP BY parcel_uid
), cred AS (  -- the other parties on the document: creditor, plaintiff
    SELECT jd.lead_id, jd.instrument_uid,
           list(DISTINCT n.raw_name ORDER BY n.raw_name) AS creditors,
           bool_or(n.name_flag = 'government'
                   OR regexp_matches(upper(n.raw_name), '__GOV__')) AS creditor_named_government
    FROM jd JOIN instrument_parties ip
      ON ip.source_id = jd.source_id AND ip.instrument_uid = jd.instrument_uid
         AND ip.role NOT IN ('debtor', 'borrower', 'grantor')
    JOIN names n ON n.source_id = ip.source_id AND n.party_id = ip.party_id
    GROUP BY ALL
), nf AS (  -- how many records in the state hold the debtor's exact name
    SELECT n.name_key, count(*) AS name_records_in_state
    FROM names n JOIN sources s ON s.source_id = n.source_id AND s.state = $state
    WHERE n.name_key IN (SELECT name_key FROM l)
    GROUP BY n.name_key
)
SELECT jd.source_id || ':' || jd.instrument_uid AS judgment_ref, l.state, l.lead_id,
       jd.source_id, k.kind AS debt_kind, jd.doc_type, jd.doc_type_raw, jd.recorded_on,
       date_diff('day', jd.recorded_on, current_date) AS age_days, jd.amount,
       c.creditors,
       CASE WHEN c.creditor_named_government OR k.creditor = 'government' THEN 'government'
            WHEN k.creditor = 'private' THEN 'private' ELSE 'unknown' END AS creditor_type,
       jd.debtor_ref, l.debtor_name, l.name_key, nf.name_records_in_state,
       -- graded on this judgment's own debtor record, never on another record of the lead:
       -- on the debtor's own parcel, or another judgment of the record is: A; the record's
       -- matcher pair or address: A; its matcher review or ZIP: B; else C, a name-only lead
       -- (the rule names the lead's grade rule, earned by some other record of the name)
       CASE WHEN p.parcel_uid IS NOT NULL OR rp.debtor_ref IS NOT NULL THEN 'A'
            WHEN rm.auto OR ra.debtor_ref IS NOT NULL THEN 'A'
            WHEN rm.review OR rz.debtor_ref IS NOT NULL THEN 'B'
            ELSE 'C' END AS grade,
       CASE WHEN p.parcel_uid IS NOT NULL THEN 'lien_names_parcel'
            WHEN rp.debtor_ref IS NOT NULL THEN 'same_record_lien_on_parcel'
            WHEN rm.auto THEN 'same_record_matcher_auto'
            WHEN ra.debtor_ref IS NOT NULL THEN 'same_record_name_address'
            WHEN rm.review THEN 'same_record_matcher_review'
            WHEN rz.debtor_ref IS NOT NULL THEN 'same_record_name_zip'
            ELSE 'name_only_lead_' || l.grade_rule END AS grade_rule,
       p.parcel_uid, pv.value AS parcel_value, pv.value_basis, pv.value_tax_year,
       pv.homestead, coalesce(s.items, []) AS senior_items, coalesce(s.known, 0) AS senior_known,
       coalesce(s.unknown, 0) AS senior_unknown,
       left(p.parcel_uid, 5) IN (SELECT fips FROM recorder_counties) AS mortgages_recorded,
       -- equity behind it only where the county's mortgages are in the index
       CASE WHEN p.parcel_uid IS NOT NULL AND coalesce(s.unknown, 0) = 0
                 AND left(p.parcel_uid, 5) IN (SELECT fips FROM recorder_counties
                           ANTI JOIN unjoined_recorders USING (fips))
            THEN pv.value - coalesce(s.known, 0) END AS equity_behind_lien,
       sol.years AS enforceable_years,
       round(sol.years - date_diff('day', jd.recorded_on, current_date) / 365.25, 2)
         AS years_left,
       -- the smaller of the amount and the equity behind it; unknown when either is (least()
       -- skips NULLs, so an unrecorded amount would read as the whole equity)
       CASE WHEN p.parcel_uid IS NOT NULL AND coalesce(s.unknown, 0) = 0
                 AND pv.value IS NOT NULL AND jd.amount IS NOT NULL
                 AND left(p.parcel_uid, 5) IN (SELECT fips FROM recorder_counties
                           ANTI JOIN unjoined_recorders USING (fips))
            THEN greatest(least(jd.amount, pv.value - coalesce(s.known, 0)), 0) END
         AS recoverable,
       l.owned_parcels, l.parcel_value AS lead_parcel_value, l.net_equity_known,
       l.homestead_any, l.owner_occupied_any, l.deeds_after_debt, l.last_deed_on,
       l.matcher_bankruptcy, l.same_name_bankruptcies, l.gate_eligible, l.gate_blocks,
       l.deceased_flag, l.owner_refs
FROM jd JOIN l USING (lead_id)
LEFT JOIN on_parcel p USING (lead_id, instrument_uid)
LEFT JOIN rec_on_parcel rp ON rp.lead_id = jd.lead_id AND rp.debtor_ref = jd.debtor_ref
LEFT JOIN rmm rm ON rm.lead_id = jd.lead_id AND rm.debtor_ref = jd.debtor_ref
LEFT JOIN raddr ra ON ra.lead_id = jd.lead_id AND ra.debtor_ref = jd.debtor_ref
LEFT JOIN rzip rz ON rz.lead_id = jd.lead_id AND rz.debtor_ref = jd.debtor_ref
LEFT JOIN senior s USING (lead_id, instrument_uid)
LEFT JOIN pv ON pv.parcel_uid = p.parcel_uid
LEFT JOIN cred c USING (lead_id, instrument_uid)
LEFT JOIN nf ON nf.name_key = l.name_key
LEFT JOIN _j_kinds k ON k.source_id = jd.source_id
LEFT JOIN _j_sol sol ON sol.state = l.state
""".replace("__DEBT__", ", ".join(f"'{t}'" for t in DEBT_TYPES)).replace(
    "__GOV__", GOVERNMENT + "|\\bTAXING UNITS?\\b"
)
JUDGMENTS_SQL = JUDGMENTS_SQL.replace("__SENIOR_KIND__", SENIOR_KIND_SQL)
JUDGMENTS_SQL = JUDGMENTS_SQL.replace("__SENIOR_ITEMS__", SENIOR_ITEMS_SQL)


def _candidates_macro() -> str:
    """v_debtor_owner_candidates for one state, as a table macro: the state filter applied in
    the first step, where the view's shared steps would otherwise be computed for the whole
    country (a filter on the view's output is not pushed into them)."""
    head = "CREATE OR REPLACE VIEW v_debtor_owner_candidates AS"
    body = VIEWS[VIEWS.index(head) + len(head) :]
    body = body[: body.index(";\n")]
    anchor = "      AND ip.source_id NOT IN (SELECT source_id FROM restricted_sources)\n"
    if body.count(anchor) != 1:
        raise ValueError("v_debtor_owner_candidates changed: update _candidates_macro")
    state_filter = ("      AND ip.source_id IN (SELECT source_id FROM sources "
                    "WHERE state = dc_state) AND s.state = dc_state\n")  # fmt: skip
    body = body.replace(anchor, anchor + state_filter)
    return f"CREATE OR REPLACE MACRO debtor_owner_candidates_for(dc_state) AS TABLE {body};"


CANDIDATES_MACRO = _candidates_macro()


def _parcel_facts_macro() -> str:
    """v_parcel_facts for one two-digit state FIPS prefix, as a table macro, for the reason
    _candidates_macro gives: every table it reads is cut to the state's parcels first."""
    head = "CREATE OR REPLACE VIEW v_parcel_facts AS"
    body = VIEWS[VIEWS.index(head) + len(head) :]
    body = body[: body.index(";\n")]
    for table, alias in (("parcels", "p"), ("owners", "o"), ("instrument_parcels", "x")):
        read = f"FROM {table} {alias} JOIN"
        if read not in body:
            raise ValueError("v_parcel_facts changed: update _parcel_facts_macro")
        # the range is what lets a table sorted by parcel skip blocks
        cut = (f"FROM (SELECT * FROM {table} WHERE left(parcel_uid, 2) = pf_fips "  # noqa: S608
               f"AND parcel_uid BETWEEN pf_fips AND pf_fips || chr(1114111)) {alias} "
               "JOIN")  # fmt: skip
        body = body.replace(read, cut)
    return f"CREATE OR REPLACE MACRO parcel_facts_for(pf_fips) AS TABLE {body};"


PARCEL_FACTS_MACRO = _parcel_facts_macro()


# Stored views, built a chunk at a time (a state, or a two-digit state FIPS prefix): computed
# for the whole country at once, their joins spill more than the disk has free.
STORED_VIEWS = {
    "debtor_owner_candidates": ("debtor_owner_candidates_for(?)", None, "state, name_key",
                                "SELECT DISTINCT state FROM sources"),
    "parcel_equity": ("v_parcel_equity", "left(parcel_uid, 2)", "parcel_uid",
                      "SELECT DISTINCT left(parcel_uid, 2) FROM parcel_values"),
    "parcel_facts": ("parcel_facts_for(?)", None, "parcel_uid",
                     "SELECT DISTINCT left(parcel_uid, 2) FROM parcels"),
    # Chain of title from the deed indexes (equity.chain_of_title): periods and facts.
    "ownership_periods": ("ownership_periods_for(?)", None,
                          "parcel_uid, source_id, valid_from, owner_seq",
                          "SELECT DISTINCT left(parcel_uid, 2) FROM instrument_parcels"),
    "chain_facts": ("chain_facts_for(?)", None, "parcel_uid, fact, subject_id, related_id",
                    "SELECT DISTINCT left(parcel_uid, 2) FROM instrument_parcels UNION "
                    "SELECT DISTINCT left(parcel_uid, 2) FROM parcels"),
}  # fmt: skip


def store_view(con: duckdb.DuckDBPyConnection, table: str, log: Any = lambda _m: None,
               resume: bool = False) -> int:  # fmt: skip
    """(Re)build a stored view (STORED_VIEWS) one chunk at a time into a new table swapped in
    at the end, sorted by its lookup key: a failed run leaves the old table in place. With
    resume (a pull: the tables it reads have not changed since), the chunks an interrupted
    run finished are kept."""
    view, chunk, order, chunks_sql = STORED_VIEWS[table]
    chunks = sorted(str(r[0]) for r in con.execute(chunks_sql).fetchall() if r[0] is not None)
    new, marks = f"_{table}_new", f"_{table}_done"
    if not (resume and {new, marks} <= _tables(con)):
        con.execute(f"DROP TABLE IF EXISTS {new}")
        con.execute(f"CREATE OR REPLACE TABLE {marks} (chunk VARCHAR)")
    done = {str(r[0]) for r in con.execute(f"SELECT chunk FROM {marks}").fetchall()}  # noqa: S608
    for c in chunks:
        if c in done:
            continue
        # a table macro takes the chunk as its argument; a view is filtered on chunk
        src, where = (view, "") if chunk is None else (view, f" WHERE {chunk} = ?")
        con.execute("BEGIN TRANSACTION")
        head = f"INSERT INTO {new} " if new in _tables(con) else f"CREATE TABLE {new} AS "
        con.execute(f"{head}SELECT * FROM {src}{where} ORDER BY {order}", [c])  # noqa: S608
        con.execute(f"INSERT INTO {marks} VALUES (?)", [c])  # noqa: S608
        con.execute("COMMIT")
        con.execute("CHECKPOINT")
        log(f"{table} {c}")
    if not chunks:  # nothing to store: an empty table with the right columns
        src = view.replace("(?)", "('')") if chunk is None else f"{view} LIMIT 0"
        con.execute(f"CREATE TABLE {new} AS SELECT * FROM {src}")  # noqa: S608
    con.execute(f"DROP TABLE IF EXISTS {table}")
    con.execute(f"ALTER TABLE {new} RENAME TO {table}")
    con.execute(f"DROP TABLE {marks}")
    con.execute("CHECKPOINT")
    row = con.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    return int(row[0]) if row else 0


def build_doc_parties(con: duckdb.DuckDBPyConnection) -> int:
    """doc_parties: instrument_parties again, sorted by document (the catalog copy is sorted
    by party), so "who else is on this document" (creditors, grantees, a parcel's document
    chain) reads a few blocks instead of the whole table. Written as sorted Parquet a key
    range at a time and loaded back (sort_table), so the peak extra disk is one copy."""
    cols = "source_id, instrument_uid, party_id, role"
    con.execute(f"CREATE OR REPLACE TABLE doc_parties AS SELECT {cols} FROM instrument_parties")  # noqa: S608
    sort_table(con, "doc_parties", "instrument_uid", _sort_work(con))
    row = con.execute("SELECT count(*) FROM doc_parties").fetchone()
    return int(row[0]) if row else 0


def build_party_names(con: duckdb.DuckDBPyConnection) -> int:
    """party_names: the names rows of every party a lead or a stored judgment refers to
    (debtor and owner records, the judgments' other parties), sorted by party_id. names is
    sorted by name_key, so a lookup by party scans it; this small copy answers the dossier,
    grading and judgment lookups in a few blocks (a full copy would not fit on disk)."""
    have = {str(r[0]) for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    # judgment_ref is source_id:instrument_uid, and an instrument_uid may hold ':' itself
    other = ("UNION SELECT dp.source_id, dp.party_id FROM judgments_ranked j "
             "JOIN doc_parties dp ON dp.source_id = j.source_id "
             "AND dp.instrument_uid = j.judgment_ref[length(j.source_id) + 2:]"
             if {"judgments_ranked", "doc_parties"} <= have else "")  # fmt: skip
    # the parties on every document recorded against a lead's parcels (a lien stack's
    # lenders, lienholders and grantees) and every owner record of those parcels
    if "doc_parties" in have:
        other += """
        UNION SELECT dp.source_id, dp.party_id
        FROM (SELECT DISTINCT unnest(parcel_uids) AS parcel_uid FROM leads) lp
        JOIN instrument_parcels x ON x.parcel_uid = lp.parcel_uid
        JOIN doc_parties dp ON dp.source_id = x.source_id AND dp.instrument_uid = x.instrument_uid
        UNION SELECT o.source_id, o.party_id
        FROM (SELECT DISTINCT unnest(parcel_uids) AS parcel_uid FROM leads) lp
        JOIN owners o ON o.parcel_uid = lp.parcel_uid"""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE _pn_refs AS
        SELECT DISTINCT split_part(r, ':', 1) AS source_id,
               r[length(split_part(r, ':', 1)) + 2:] AS party_id
        FROM (SELECT unnest(debtor_refs || owner_refs) AS r FROM leads)
        {other}""")  # noqa: S608
    con.execute("""
        CREATE OR REPLACE TABLE party_names AS
        SELECT n.* FROM names n
        WHERE n.party_id IN (SELECT party_id FROM _pn_refs)
          AND (n.source_id, n.party_id) IN (SELECT (source_id, party_id) FROM _pn_refs)
        ORDER BY n.party_id""")
    con.execute("DROP TABLE _pn_refs")
    con.execute("CHECKPOINT")
    row = con.execute("SELECT count(*) FROM party_names").fetchone()
    return int(row[0]) if row else 0


# Names that may print a trust (equity.matching.names.TRUST_MARK, any case): only these are
# parsed by build_trust_facts; the parser decides.
TRUST_PREFILTER = r"(?i)\b(TRUST|TRST|TRS?|TRUSTEES?|TTEES?)\b"
TRUST_FACT_COLUMNS = {"source_id": "VARCHAR", "party_id": "VARCHAR", "fact": "VARCHAR",
                      "value_text": "VARCHAR", "value_date": "DATE", "printed": "VARCHAR",
                      "source_field": "VARCHAR", "rule_version": "VARCHAR"}  # fmt: skip


def build_trust_facts(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None) -> int:
    """trust_facts: what each indexed name prints about a trust (equity.matching.names
    .trust_facts: trust_name, trust_revocability, trust_date; docs/definitions.md "Trust
    facts"), one row per fact with the field it was read from (party.raw_name) and the rule
    version, sorted by party_id. Nothing is stored for a name that prints none. The rows are
    written as JSON lines next to the index and loaded (a Python UDF would need numpy), then
    swapped in: a failed run leaves the old table."""
    from equity.matching.names import TRUST_FACTS_VERSION, trust_facts

    work = _sort_work(con)
    work.mkdir(parents=True, exist_ok=True)
    path = work / "trust_facts.jsonl"
    n = 0
    cur = con.execute("SELECT source_id, party_id, raw_name FROM names "
                      "WHERE regexp_matches(raw_name, ?)", [TRUST_PREFILTER])  # fmt: skip
    with path.open("w") as out:
        while rows := cur.fetchmany(100_000):
            for sid, pid, raw in rows:
                for f in trust_facts(raw):
                    out.write(json.dumps({
                        "source_id": sid, "party_id": pid, "fact": f["fact"],
                        "value_text": f["value"],
                        "value_date": f["value_date"].isoformat() if f["value_date"] else None,
                        "printed": f["printed"], "source_field": "party.raw_name",
                        "rule_version": TRUST_FACTS_VERSION}) + "\n")  # fmt: skip
                    n += 1
    cols = ", ".join(f"{c} {t}" for c, t in TRUST_FACT_COLUMNS.items())
    con.execute(f"CREATE OR REPLACE TABLE _trust_facts_new ({cols})")
    if n:
        spec = "{" + ", ".join(f"'{c}': '{t}'" for c, t in TRUST_FACT_COLUMNS.items()) + "}"
        con.execute(f"INSERT INTO _trust_facts_new SELECT * FROM read_json(?, "  # noqa: S608
                    f"format = 'newline_delimited', columns = {spec}) "
                    "ORDER BY party_id, source_id, fact", [str(path)])  # fmt: skip
    path.unlink(missing_ok=True)
    con.execute("DROP TABLE IF EXISTS trust_facts")
    con.execute("ALTER TABLE _trust_facts_new RENAME TO trust_facts")
    con.execute("CHECKPOINT")
    log(f"trust_facts {n:,}")
    return n


def _sol_years(config_dir: Path | None = None) -> dict[str, float]:
    """Confirmed judgment enforcement periods (config/sol.yaml: a statute and a confirmer)."""
    from equity.config import _load

    out = {}
    for st, e in (_load("sol.yaml", config_dir).get("states") or {}).items():
        e = e or {}
        if e.get("statute") and e.get("confirmed_by") and e.get("judgment_enforceable_years"):
            out[str(st)] = float(e["judgment_enforceable_years"])
    return out


JUDGMENTS_BUCKET = 20_000  # A/B leads per judgments chunk: New York's at once ran out of memory


_LEAD_RECORDS_SQL = """
CREATE OR REPLACE TEMP TABLE _lead_names AS
SELECT s.state, n.name_key, n.source_id AS src, n.party_id AS pid
FROM names n JOIN sources s USING (source_id)
JOIN (__NAMES__) k ON k.name_key = n.name_key AND k.state = s.state
WHERE n.name_flag IS NULL;
CREATE OR REPLACE TEMP TABLE _lead_owners AS
SELECT * FROM _lead_names l WHERE EXISTS (
    SELECT 1 FROM owners o WHERE o.source_id = l.src AND o.party_id = l.pid);
CREATE OR REPLACE TEMP TABLE _lead_debtors AS
SELECT DISTINCT l.* FROM _lead_names l
JOIN instrument_parties ip ON ip.source_id = l.src AND ip.party_id = l.pid
JOIN instruments i ON i.source_id = ip.source_id AND i.instrument_uid = ip.instrument_uid
WHERE i.doc_type IN (__DEBT__) AND ip.role IN ('debtor', 'borrower', 'grantor')
  AND l.src NOT IN (SELECT source_id FROM restricted_sources);
DROP TABLE _lead_names"""


def _lead_records(con: duckdb.DuckDBPyConnection, names: str) -> None:
    """Every debtor and owner record behind each name and state in `names`, by the rules of
    v_debtor_owner_candidates, in _lead_debtors and _lead_owners: its lists of refs stop at 20,
    and an owner of 25 lots is often 25 owner records."""
    debt = ", ".join(f"'{t}'" for t in DEBT_TYPES)
    con.execute(_LEAD_RECORDS_SQL.replace("__NAMES__", names).replace("__DEBT__", debt))


def _build_stamp(con: duckdb.DuckDBPyConnection, *rules: str) -> str:
    """What a stored table's chunks are built from: the rules (SQL and settings) and the state
    of everything loaded. A half-finished build of another stamp is started over."""
    state = [con.execute(sql).fetchall() for sql in (
        "SELECT source_id, version, indexed_at::VARCHAR FROM sources ORDER BY 1",
        "SELECT source_id, version, loaded_at::VARCHAR FROM supplement_runs ORDER BY 1",
        "SELECT state, version, indexed_at::VARCHAR FROM matcher_runs ORDER BY 1",
        "SELECT source_id FROM restricted_sources ORDER BY 1")]  # fmt: skip
    text = json.dumps([rules, _LEAD_RECORDS_SQL, state], default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def _resumable(con: duckdb.DuckDBPyConnection, table: str, stamp: str) -> bool:
    """Whether an unfinished build of `table` (_<table>_new, _<table>_done) has this stamp."""
    have = {str(r[0]): r[1] for r in con.execute(
        "SELECT table_name, comment FROM duckdb_tables()").fetchall()}  # fmt: skip
    return f"_{table}_new" in have and have.get(f"_{table}_done") == stamp


def _start_over(con: duckdb.DuckDBPyConnection, table: str, stamp: str) -> None:
    con.execute(f"DROP TABLE IF EXISTS _{table}_new")
    con.execute(f"CREATE OR REPLACE TABLE _{table}_done (state VARCHAR, bucket INTEGER, "
                "buckets INTEGER)")  # fmt: skip
    con.execute(f"COMMENT ON TABLE _{table}_done IS '{stamp}'")


def store_judgments(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None,
                    config_dir: Path | None = None, resume: bool = True) -> int:  # fmt: skip
    """(Re)build the stored judgments table (JUDGMENTS_SQL) one state at a time, and a big
    state in name buckets of about JUDGMENTS_BUCKET leads, into a new table swapped in at
    the end; with resume, a rerun after a failure keeps the chunks it finished
    (_judgments_done). Reads leads (store_leads first). Returns the rows stored."""
    from equity.matching.resolve import debt_kinds, kind_attributes

    attrs, _restricted = kind_attributes()
    kinds = debt_kinds()
    con.execute("CREATE OR REPLACE TEMP TABLE _j_kinds (source_id VARCHAR, kind VARCHAR, "
                "creditor VARCHAR)")  # fmt: skip
    rows = [[s, k, attrs.get(k, {}).get("creditor")] for s, k in sorted(kinds.items())]
    if rows:
        con.executemany("INSERT INTO _j_kinds VALUES (?, ?, ?)", rows)
    con.execute("CREATE OR REPLACE TEMP TABLE _j_sol (state VARCHAR, years DOUBLE)")
    sol = sorted(_sol_years(config_dir).items())
    if sol:
        con.executemany("INSERT INTO _j_sol VALUES (?, ?)", [list(r) for r in sol])
    sql = "SELECT state, count(*) FROM leads WHERE grade IN ('A', 'B') GROUP BY state"
    counts = {str(st): int(n) for st, n in con.execute(sql).fetchall()}
    chunks = [(st, max(1, -(-counts[st] // JUDGMENTS_BUCKET))) for st in sorted(counts)]
    stamp = _build_stamp(con, JUDGMENTS_SQL, str(rows), str(sol))
    resume = resume and _resumable(con, "judgments", stamp)
    if not resume:
        _start_over(con, "judgments", stamp)
    # its same-name counts are the leads'
    bankruptcy_facts.begin_coverage(con, "judgments_ranked", resume, "leads")
    done = {(str(s), int(b), int(n)) for s, b, n in con.execute(
        "SELECT state, bucket, buckets FROM _judgments_done").fetchall()}  # fmt: skip
    _lead_records(con, "SELECT DISTINCT name_key, state FROM leads WHERE grade IN ('A', 'B')")
    for state, buckets in chunks:
        for bucket in range(buckets):
            if (state, bucket, buckets) in done:
                continue
            exists = con.execute("SELECT count(*) FROM duckdb_tables() "
                                 "WHERE table_name = '_judgments_new'").fetchone()  # fmt: skip
            head = ("INSERT INTO _judgments_new " if exists and exists[0]
                    else "CREATE TABLE _judgments_new AS ")  # fmt: skip
            con.execute(head + JUDGMENTS_SQL,
                        {"state": state, "buckets": buckets, "bucket": bucket})  # fmt: skip
            con.execute("INSERT INTO _judgments_done VALUES (?, ?, ?)", [state, bucket, buckets])
            con.execute("CHECKPOINT")
            log(f"judgments {state}" + (f" {bucket + 1}/{buckets}" if buckets > 1 else ""))
    exists = con.execute("SELECT count(*) FROM duckdb_tables() "
                         "WHERE table_name = '_judgments_new'").fetchone()  # fmt: skip
    if not (exists and exists[0]):
        con.execute("CREATE TABLE _judgments_new AS " + JUDGMENTS_SQL,
                    {"state": "", "buckets": 1, "bucket": 0})  # fmt: skip
    con.execute("DROP TABLE IF EXISTS judgments_ranked")
    con.execute("CREATE TABLE judgments_ranked AS SELECT * FROM _judgments_new "
                "ORDER BY state, recoverable DESC NULLS LAST, amount DESC NULLS LAST")  # fmt: skip
    con.execute("DROP TABLE _judgments_new")
    bankruptcy_facts.finish_coverage(con, "judgments_ranked")
    for table in ("_judgments_done", "_lead_debtors", "_lead_owners"):
        con.execute(f"DROP TABLE IF EXISTS {table}")
    con.execute("CHECKPOINT")
    row = con.execute("SELECT count(*) FROM judgments_ranked").fetchone()
    return int(row[0]) if row else 0


LEADS_BUCKET = 25_000  # candidates per leads chunk: New York's 283k at once ran out of disk


def _store_court_judgments(con: duckdb.DuckDBPyConnection) -> int:
    from equity.court_judgments import store_court_judgments

    return store_court_judgments(con)


def store_unjoined(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None) -> int:
    """unjoined_recorders (equity.mortgage_search.unjoined_sql). The roll is every
    parcel the county's sources list, but for a recorder's own list with no values."""
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM unjoined_recorders")
        rows_sql = unjoined_sql(
            "instruments", "instrument_parcels", "source_id, instrument_uid",
            "(SELECT parcel_uid FROM parcels WHERE source_id NOT IN (SELECT source_id FROM "
            "instruments WHERE doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')) "
            "OR source_id IN (SELECT source_id FROM parcel_values))", "parcel_links")  # fmt: skip
        con.execute(f"INSERT INTO unjoined_recorders {rows_sql}")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    rows = con.execute("SELECT source_id, fips, on_roll, lots FROM unjoined_recorders "
                       "ORDER BY ALL").fetchall()  # fmt: skip
    for sid, fips, on_roll, lots in rows:
        log(f"unjoined_recorders: {sid} in {fips}: {on_roll:,} of {lots:,} lots are on the roll")
    return len(rows)


def store_recorder_coverage(con: duckdb.DuckDBPyConnection) -> int:
    """recorder_counties: the county FIPS codes (first 5 of parcel_uid) where the index holds
    recorded mortgages, deeds of trust or releases. Elsewhere senior debt on a parcel is
    unknown, so equity behind a lien is unknown too (never the gross value)."""
    con.execute("""
        CREATE OR REPLACE TABLE recorder_counties AS
        SELECT DISTINCT left(x.parcel_uid, 5) AS fips
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', 'RELEASE')""")
    row = con.execute("SELECT count(*) FROM recorder_counties").fetchone()
    return int(row[0]) if row else 0


def store_leads(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None,
                resume: bool = True) -> None:  # fmt: skip
    """(Re)build the stored leads table (LEADS_SQL) one state at a time, and a big state in
    name buckets of about LEADS_BUCKET candidates, so no chunk's joins spill much to disk,
    into a new table swapped in at the end: a failed run leaves the old leads in place.
    With resume, a rerun after a failure keeps the chunks it finished (_leads_done). It
    reads debtor_owner_candidates and parcel_equity (compact stores them first)."""
    _lead_records(con, "SELECT DISTINCT name_key, state FROM debtor_owner_candidates")
    sql = "SELECT state, count(*) FROM debtor_owner_candidates GROUP BY state ORDER BY state"
    chunks = [
        (str(st), max(1, -(-int(n) // LEADS_BUCKET))) for st, n in con.execute(sql).fetchall()
    ]
    stamp = _build_stamp(con, LEADS_SQL)
    resume = resume and _resumable(con, "leads", stamp)
    if not resume:
        _start_over(con, "leads", stamp)
    done = {(str(s), int(b), int(n)) for s, b, n in con.execute(
        "SELECT state, bucket, buckets FROM _leads_done").fetchall()}  # fmt: skip
    # how far a same-name count of 0 can be trusted
    bankruptcy_facts.begin_coverage(con, "leads", resume)
    bankruptcy_facts.same_name_counts(con, "SELECT name_key FROM debtor_owner_candidates")
    for state, buckets in chunks:
        for bucket in range(buckets):
            if (state, bucket, buckets) in done:
                continue
            exists = con.execute("SELECT count(*) FROM duckdb_tables() "
                                 "WHERE table_name = '_leads_new'").fetchone()  # fmt: skip
            head = (
                "INSERT INTO _leads_new " if exists and exists[0] else "CREATE TABLE _leads_new AS "
            )
            con.execute(head + LEADS_SQL, {"state": state, "buckets": buckets, "bucket": bucket})
            con.execute("INSERT INTO _leads_done VALUES (?, ?, ?)", [state, bucket, buckets])
            con.execute("CHECKPOINT")
            log(f"leads {state}" + (f" {bucket + 1}/{buckets}" if buckets > 1 else ""))
    exists = con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = '_leads_new'"
                         ).fetchone()  # fmt: skip
    if not (exists and exists[0]):  # no candidates: an empty table with the right columns
        con.execute("CREATE TABLE _leads_new AS " + LEADS_SQL,
                    {"state": "", "buckets": 1, "bucket": 0})  # fmt: skip
    con.execute("DROP TABLE IF EXISTS leads")
    con.execute("CREATE TABLE leads AS SELECT * FROM _leads_new ORDER BY lead_id")
    con.execute("DROP TABLE _leads_new")
    bankruptcy_facts.finish_coverage(con, "leads")
    # a half-built judgments table was read from the leads just replaced
    for table in ("_leads_done", "_lead_debtors", "_lead_owners", "_judgments_new",
                  "_judgments_done"):  # fmt: skip
        con.execute(f"DROP TABLE IF EXISTS {table}")
    con.execute("CHECKPOINT")


def _sync_restricted_docs(
    con: duckdb.DuckDBPyConnection, source_id: str | None = None, log: Any = lambda _m: None
) -> int:
    """restricted_docs.sync, and for a source with a type no longer hidden: the next build
    reads it again (its names are only in the lake; not while source_id, it, is being read)
    and loads its state's matcher rows again. Returns the documents hidden."""
    before = restricted_docs.types(con)
    found = restricted_docs.sync(con, source_id)
    for sid in sorted({s for s, _t in before - restricted_docs.types(con)}):
        con.execute("DELETE FROM matcher_runs WHERE split_part(state, '-', 1) = ?",
                    [_state_of(sid)])  # fmt: skip
        if con.execute("UPDATE sources SET version = '' WHERE source_id = ?", [sid]
                       ).fetchall() != [(0,)] and not source_id:  # fmt: skip
            log(f"{sid}: a type is no longer hidden; the next build reads its names again")
    return found


def _withhold_restricted_docs(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None) -> bool:
    """equity.restricted_docs over the whole index, before the leads and other tables made from
    it are stored: for sources read before the rule or their recorder config changed, and for
    the matcher's rows. All of it or none (a crash part way would leave names no later run
    looks for), with what an interrupted pull stored from them. Whether any search table's
    rows went; locators go first."""
    con.execute("BEGIN TRANSACTION")
    try:
        found = _sync_restricted_docs(con, log=log)
        named = found > 0 and restricted_docs.named(con)
        if named:
            drop_locators(con)
            restricted_docs.withhold(con)
            for view in STORED_VIEWS:  # the chunks store_view(resume=True) would keep
                con.execute(f"DROP TABLE IF EXISTS _{view}_new")
                con.execute(f"DROP TABLE IF EXISTS _{view}_done")
            if "_pull_state" in _tables(con):
                con.execute("DELETE FROM _pull_state WHERE starts_with(step, 'step ')")
        if found:
            restricted_docs.withhold_matches(con)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return named


def compact(con: duckdb.DuckDBPyConnection, only: Iterable[str] | None = None) -> None:
    """Rewrite the search tables sorted by their lookup keys, so DuckDB's per-block min/max
    skips almost everything on an exact name or word lookup. `only` re-sorts just those
    tables (and skips the rest of the work)."""
    sync_restricted(con)  # the candidates view reads it: today's restricted_kinds
    chain_of_title.sync_subtypes(con)  # the chain reads it: today's recorder code tables
    null_zero_values(con)
    if only is not None:
        keys = dict(SORT_KEYS)
        moved = {"locators", *(t for t, _col in LOCATED)} & set(only)
        if moved:
            drop_locators(con)
        for table in only:
            if table == "locators":
                continue  # built last, from the tables as they end up
            if table == "word_edits":
                fill_word_edits(con)
                continue
            if table == "docket_fts":
                build_docket_fts(con)
                continue
            if table == "leads":
                store_recorder_coverage(con)
                store_unjoined(con, log=print)
                store_leads(con, log=print)
                continue
            if table == "judgments_ranked":
                store_recorder_coverage(con)
                store_unjoined(con, log=print)
                store_judgments(con, log=print)
                continue
            if table == "court_judgments":
                from equity.court_judgments import store_court_judgments

                store_recorder_coverage(con)
                store_unjoined(con, log=print)
                store_court_judgments(con, log=print)
                continue
            if table == "doc_parties":
                build_doc_parties(con)
                continue
            if table == "party_names":
                build_party_names(con)
                continue
            if table == "bankruptcy_facts":
                bankruptcy_facts.store(con, log=print)
                continue
            if table == "trust_facts":
                build_trust_facts(con, log=print)
                continue
            if table == "mortgage_lots":
                legal_lots.store(con, log=print)
                continue
            if table == "other_interest_lots":
                other_interest.build(con, log=print)
                continue
            if table == "unjoined_recorders":
                store_unjoined(con, log=print)
                continue
            if table == "docket_events":
                docket_events.store(con, log=print)
                continue
            if table == "listing_sites":
                parcel_context.store(con, log=print)
                continue
            if table in STORED_VIEWS:
                if table == "parcel_equity":
                    store_unjoined(con, log=print)
                store_view(con, table, log=print)
                continue
            sort_table(con, table, keys[table], _sort_work(con))
        if moved:
            build_locators(con, log=print)
        return
    drop_locators(con)
    parcel_crosswalk.apply_to_index(con)  # an index built before the rule
    payoff_links.apply_to_index(con)  # an index built before the rule
    _withhold_restricted_docs(con, log=print)
    for table, key in SORT_KEYS:
        sort_table(con, table, key, _sort_work(con))
    # word_sounds keeps its primary key (INSERT OR IGNORE relies on it).
    con.execute("CREATE OR REPLACE TABLE _ws (word VARCHAR PRIMARY KEY, sound VARCHAR)")
    con.execute("INSERT INTO _ws SELECT * FROM word_sounds ORDER BY sound, word")
    con.execute("DROP TABLE word_sounds")
    con.execute("ALTER TABLE _ws RENAME TO word_sounds")
    fill_word_edits(con)
    build_docket_fts(con)
    # The leads view, stored: computing it takes seconds, too slow for an MCP client.
    store_view(con, "debtor_owner_candidates")
    legal_lots.store(con)  # parcel_equity reads it
    other_interest.build(con)  # and this
    store_unjoined(con)  # and this
    store_view(con, "parcel_equity")
    store_view(con, "parcel_facts")
    bankruptcy_facts.store(con)
    docket_events.store(con)
    parcel_context.store(con)
    store_view(con, "ownership_periods")
    store_view(con, "chain_facts")
    store_recorder_coverage(con)
    store_leads(con)
    build_doc_parties(con)
    store_judgments(con)
    _store_court_judgments(con)
    build_party_names(con)
    build_trust_facts(con)
    build_locators(con)


SHARE_PREFIX = "_search_index"
PART_BYTES = 40_000_000  # object storage takes 50 MB per object; stay well under it
TABLES = ("sources", *PER_SOURCE, "payoff_links", "addresses", "word_sounds", "word_edits",
          "matcher_runs", "restricted_types", "restricted_parties", "supplement_runs",
          *SUPPLEMENTS,
          *(f"m_{t}" for t in MATCHER))  # fmt: skip


class ExportRefusedError(RuntimeError):
    """This index is missing what the shared one has."""


def stored_manifest(store: Any) -> bytes | None:
    """The shared export's manifest; None when storage lists none. An error reading it raises:
    it does not mean there is none."""
    if "manifest.json" not in store.list_dir(f"{SHARE_PREFIX}/")[0]:
        return None
    raw: bytes = store.download(f"{SHARE_PREFIX}/manifest.json")
    return raw


def part_key(manifest: dict[str, Any], table: str, name: str) -> str:
    """Where a part is stored: in the export's own folder, or, for exports made before each
    had one, directly under SHARE_PREFIX."""
    folder = manifest.get("folder")
    return "/".join(x for x in (SHARE_PREFIX, folder, table, name) if x)


MAX_LOST_ROWS = 0.05  # share of a table's rows an export may have fewer than the last


def losses(con: duckdb.DuckDBPyConnection, last: dict[str, Any]) -> list[str]:
    """What the last export (its manifest) has and this index does not: sources not dropped on
    purpose, tables with over MAX_LOST_ROWS fewer rows, sources left with none of their rows."""
    now = {str(s): json.loads(r or "{}") for s, r in
           con.execute("SELECT source_id, rows FROM sources").fetchall()}  # fmt: skip
    # a drop from before the shared index read the source (again) says nothing about it now
    read = last.get("indexed") or {}
    dropped = {str(s) for s, at in con.execute(
        "SELECT source_id, epoch(dropped_at) FROM dropped_sources").fetchall()
        if at >= read.get(s, 0)} if "dropped_sources" in _tables(con) else set()  # fmt: skip
    out = [f"source {s} is missing, and was not dropped" for s in
           sorted(set(last.get("sources") or {}) - set(now) - dropped)]  # fmt: skip
    # an addition may have read a source again since this index was pulled
    here = con.execute("SELECT source_id, version, epoch(indexed_at) FROM sources ORDER BY 1")
    for s, v, at in here.fetchall():
        if v != (last.get("sources") or {}).get(s, v) and at < read.get(s, 0):
            out.append(f"source {s} is older here than in the shared index")
    for s, n in sorted((last.get("source_rows") or {}).items()):
        if n and s in now and not sum(now[s].values()):
            out.append(f"source {s} had {n:,} rows and has none")
    have = _tables(con)
    for t, n in sorted((last.get("rows") or {}).items()):
        got = _count(con, t) if t in have else 0
        if t in CONFIG_TABLES:  # fewer is a type no longer hidden
            continue
        if got < n * (1 - MAX_LOST_ROWS):
            out.append(f"table {t} had {n:,} rows and has {got:,}")
    return out


def _count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    return int(con.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # type: ignore[index]  # noqa: S608


def upload_tables(con: duckdb.DuckDBPyConnection, store: Any, folder: str,
                  tables: Iterable[str], work: Path,
                  log: Any = print) -> dict[str, Any]:  # fmt: skip
    """Upload tables as sorted Parquet parts under a folder of their own and list them back.
    Returns the manifest's words for them: the parts per table, their hashes, the rows."""
    import shutil

    sort = dict(SORT_KEYS) | {"sources": "source_id", "word_sounds": "sound", "word_edits": "del"}
    shutil.rmtree(work, ignore_errors=True)
    parts: dict[str, list[str]] = {}
    hashes: dict[str, str] = {}  # lets a pull check each part, and skip those it already has
    rows: dict[str, int] = {}
    for t in tables:
        out = work / t
        out.mkdir(parents=True)
        order = f" ORDER BY {sort[t]}" if t in sort else ""
        con.execute(f"COPY (SELECT * FROM {t}{order}) TO '{out}' "  # noqa: S608
                    f"(FORMAT parquet, COMPRESSION zstd, FILE_SIZE_BYTES {PART_BYTES}, "
                    "ROW_GROUP_SIZE 100000)")  # fmt: skip
        sizes: dict[str, int] = {}
        for part in sorted(out.glob("*.parquet")):
            data = part.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            # named by its content: code from before folders looks for this name beside the old
            # parts, finds none and stops, where data_0.parquet would load the export before
            name = f"{part.stem}-{digest[:16]}.parquet"
            store.upload(part_key({"folder": folder}, t, name), data)
            hashes[f"{t}/{name}"] = digest
            sizes[name] = len(data)
        stored = store.list_dir(f"{SHARE_PREFIX}/{folder}/{t}/")[0] if sizes else {}
        if bad := sorted(n for n, size in sizes.items() if stored.get(n) != size):
            raise RuntimeError(f"not switched to the new export: {t}/{bad[0]} was not stored whole")
        parts[t], rows[t] = sorted(sizes), _count(con, t)
        shutil.rmtree(out)  # free each table's copy as soon as it is uploaded
        log(f"exported {t}: {len(sizes)} parts")
    return {"tables": parts, "sha256": hashes, "rows": rows}


def versions_stamp(versions: Mapping[str, str]) -> str:
    """What the supplement tables of a source were read at, in one short word: a table added to
    SUPPLEMENTS, or a rule's table written again, changes it where the source's version does not."""
    return hashlib.sha256(json.dumps(versions, sort_keys=True).encode()).hexdigest()[:16]


def source_words(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    """The manifest's words for the sources of an index: versions (of their supplement tables
    too), rows, when they were read."""
    listed = con.execute(
        "SELECT source_id, version, rows, epoch(indexed_at) FROM sources").fetchall()  # fmt: skip
    supplements = con.execute("SELECT source_id, counts FROM supplement_runs").fetchall()
    return {
        "supplements": {
            s: versions_stamp(json.loads(c or "{}").get("_versions") or {}) for s, c in supplements
        },
        "sources": {s: v for s, v, _, _ in listed},
        "source_rows": {s: sum(json.loads(r or "{}").values()) for s, _, r, _ in listed},
        "indexed": {s: at for s, _, _, at in listed},
    }


def export(con: duckdb.DuckDBPyConnection, store: Any, work: Path, log: Any = print,
           accept_losses: bool = False) -> int:  # fmt: skip
    """Upload the index to object storage as sorted Parquet parts plus a manifest, so other
    machines can pull it instead of rebuilding. Returns the number of files uploaded.

    The parts go into a new folder, are listed back and compared, and only then does the
    manifest name that folder: until then, and if this stops anywhere, a pull gets the last
    export whole. The last export's files stay (its folder is logged; deleting it is the
    owner's call). Raises ExportRefusedError before uploading when this index lost sources or
    a large share of rows against the last export (`losses`), unless accept_losses."""
    import shutil

    def refuse(lost: list[str]) -> None:
        shown = "; ".join(lost[:10]) + (f"; and {len(lost) - 10} more" if len(lost) > 10 else "")
        raise ExportRefusedError(f"not exported, the shared index has more: {shown}")

    raw = stored_manifest(store)
    last = json.loads(raw) if raw else {}
    if not accept_losses and (lost := losses(con, last)):
        refuse(lost)
    at = datetime.now(UTC)
    folder = f"export-{at:%Y%m%dT%H%M%S%fZ}"
    manifest: dict[str, Any] = {"exported_at": at.isoformat(), "folder": folder,
                                **upload_tables(con, store, folder, TABLES, work, log)}  # fmt: skip
    sent = sum(len(names) for names in manifest["tables"].values())
    manifest |= source_words(con)
    if "dropped_sources" in _tables(con):
        manifest["dropped"] = {s: str(d) for s, d in con.execute(
            "SELECT source_id, dropped_at FROM dropped_sources").fetchall()}  # fmt: skip
        manifest["dropped_states"] = {s: st for s, st in con.execute(
            "SELECT source_id, states FROM dropped_sources").fetchall()}  # fmt: skip
    # another machine may have finished an export during this one: never replace it with less
    if (now := stored_manifest(store)) != raw:
        last = json.loads(now) if now else {}
        if lost := losses(con, last):
            refuse(lost)
    store.upload(f"{SHARE_PREFIX}/manifest.json",
                 json.dumps(manifest, indent=1, sort_keys=True).encode())  # fmt: skip
    if last:
        log(f"the last export is still stored under {part_key(last, '', '') or SHARE_PREFIX}")
    shutil.rmtree(work, ignore_errors=True)
    return sent + 1


def add_missing_columns(con: duckdb.DuckDBPyConnection, table: str,
                        parquet: str | list[str]) -> list[str]:  # fmt: skip
    """Add to table every column the Parquet file(s) have and it lacks (matcher output and
    exported tables can carry columns beyond SCHEMA's core ones), so an INSERT ... BY NAME
    from them binds. Returns the names added."""
    have = {r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
        [table]).fetchall()}  # fmt: skip
    added = []
    for name, typ, *_ in con.execute("DESCRIBE SELECT * FROM read_parquet(?)",
                                     [parquet]).fetchall():  # fmt: skip
        if name not in have:
            con.execute(f'ALTER TABLE {table} ADD COLUMN "{name}" {typ}')
            added.append(str(name))
    return added


def manifest_path(db: Path) -> Path:
    """Where pull keeps the manifest of the export it loaded, next to the index file."""
    return db.with_suffix(".manifest.json")


def unshared_path(db: Path) -> Path:
    """Exists while the index at db holds changes refresh has not exported: "compact" until its
    stored tables are up to date, then "export"."""
    return db.with_suffix(".unshared")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


PULL_WORKERS = 8  # parts downloaded at once


def _resume_pull(tmp: Path, export: str) -> duckdb.DuckDBPyConnection | None:
    """The half-loaded file an interrupted pull of this same export left, opened to go on
    from the step it reached; None when there is none, or it is of another export."""
    if not tmp.exists():
        return None
    con = None
    try:
        con = connect(tmp)
        if con.execute("SELECT count(*) FROM _pull_state WHERE step = ?",
                       [f"export {export}"]).fetchone() == (1,):  # fmt: skip
            return con
    except duckdb.Error:
        pass  # not a pull's file, or one it could not finish writing: start again
    if con is not None:
        con.close()
    return None


def pull(store: Any, db: Path, work: Path, log: Any = print, cache: Path | None = None,
         force: bool = False) -> int:  # fmt: skip
    """Download an exported index and load it into a new local file at db (replacing it).
    Returns the number of sources in it.

    Every byte downloaded is billed bandwidth (the export is about 34 GB), so: when db exists
    and was loaded from the same export (its saved manifest is byte-identical to the stored
    one, and db was not written since), nothing is downloaded unless force. With cache, parts
    are kept in that directory and a part whose SHA-256 matches the manifest is reused
    instead of downloaded; parts no longer in the export are deleted from it. Exports made
    before the manifest carried hashes are always downloaded in full.

    A pull that is killed goes on from the last table or stored step it finished when run
    again (_pull_state in the half-loaded file), as long as the export is the same one."""
    import shutil
    from concurrent.futures import ThreadPoolExecutor
    from functools import partial

    raw = store.download(f"{SHARE_PREFIX}/manifest.json")
    mark = manifest_path(db)
    layers = index_additions.layers(json.loads(raw))
    # Current only if the saved manifest matches and db was not written after it (a local
    # build since then means db is no longer that export), and db holds the additions (code
    # from before them loads the export without).
    current = (not force and db.exists() and mark.exists() and mark.read_bytes() == raw
               and db.stat().st_mtime <= mark.stat().st_mtime
               and index_additions.holds(db, layers[1:]))  # fmt: skip
    if current:
        log(f"{db} is already the shared export of {json.loads(raw).get('exported_at')}; "
            "nothing downloaded")  # fmt: skip
        ro = connect(db, read_only=True)
        try:
            return int(ro.execute("SELECT count(*) FROM sources").fetchone()[0])  # type: ignore[index]
        finally:
            ro.close()
    manifest = json.loads(raw)
    tmp = db.with_suffix(".pull.duckdb")
    export_id = hashlib.sha256(raw).hexdigest() + ("+" if len(layers) > 1 else "")
    con = _resume_pull(tmp, export_id)
    if con is None:
        shutil.rmtree(work, ignore_errors=True)
        for stale in (tmp, Path(f"{tmp}.wal")):
            stale.unlink(missing_ok=True)
        con = connect(tmp)
        con.execute("CREATE TABLE _pull_state (step VARCHAR)")
        con.execute("INSERT INTO _pull_state VALUES (?)", [f"export {export_id}"])
    done = {str(r[0]) for r in con.execute("SELECT step FROM _pull_state").fetchall()}
    if len(done) > 1:
        log(f"resuming an interrupted pull: {len(done) - 1} steps already done")
    fetched = reused = 0

    def fetch(t: str, wanted: Mapping[str, Any], name: str) -> bool:
        """Download one part unless a whole copy is here. True when it was downloaded.
        wanted: every part this pull loads of the table, and the layer it is of."""
        layer = wanted[name]
        home = (cache or work) / t
        part, want = home / name, (layer.get("sha256") or {}).get(f"{t}/{name}")
        plain = home / f"{name.split('-')[0]}.parquet"  # a cache from before parts named by hash
        if (want and not part.exists() and plain.name not in wanted
                and plain.exists() and _sha256(plain) == want):  # fmt: skip
            plain.replace(part)
        if part.exists() and (_sha256(part) == want if want else cache is None):
            return False  # without a cache, work holds only this export's finished parts
        data = store.download(part_key(layer, t, name))
        if want and hashlib.sha256(data).hexdigest() != want:
            log(f"{t}/{name} did not arrive whole; downloading it again")
            data = store.download(part_key(layer, t, name))
            if hashlib.sha256(data).hexdigest() != want:
                raise ValueError(f"{t}/{name} is not the part the export's manifest names")
        half = part.with_suffix(".half")
        half.write_bytes(data)
        half.replace(part)
        return True

    for t in dict.fromkeys(t for layer in layers for t in layer["tables"]):
        if f"table {t}" in done:
            continue
        # One table at a time, its download deleted once loaded (unless cached): peak disk
        # is the index plus one table's Parquet, not twice the index.
        home = (cache or work) / t
        home.mkdir(parents=True, exist_ok=True)
        # by name: an addition's part that is the export's too (named by its content) is one
        parts = {name: layer for layer in layers for name in layer["tables"].get(t, ())}
        with ThreadPoolExecutor(PULL_WORKERS) as ex:
            new = sum(ex.map(partial(fetch, t, parts), parts))
        fetched += new
        reused += len(parts) - new
        paths = [str(home / f) for f in manifest["tables"].get(t, ())]
        if paths:
            add_missing_columns(con, t, paths)  # an export can carry columns SCHEMA lacks
        con.execute("BEGIN TRANSACTION")
        con.execute(f"DELETE FROM {t}")  # noqa: S608
        if paths:
            con.execute(f"INSERT INTO {t} BY NAME SELECT * FROM read_parquet(?)",  # noqa: S608
                        [paths])  # fmt: skip
        said = (manifest.get("rows") or {}).get(t)
        if said is not None and (got := _count(con, t)) != said:
            con.execute("ROLLBACK")
            raise ValueError(f"{t}: {got:,} rows loaded, {said:,} exported")
        for layer in layers[1:]:
            more = [str(home / f) for f in layer["tables"].get(t, ())]
            index_additions.load(con, t, more, layer)
        con.execute("INSERT INTO _pull_state VALUES (?)", [f"table {t}"])
        con.execute("COMMIT")
        con.execute("CHECKPOINT")
        if cache is None:
            shutil.rmtree(home)
        else:
            for stale in {p.name for p in home.glob("*.parquet")} - parts.keys():
                (home / stale).unlink()
        log(f"pulled {t}: {len(parts)} parts")
    log(f"{fetched} parts downloaded, {reused} reused from {cache}" if cache else
        f"{fetched} parts downloaded")  # fmt: skip
    n = int(con.execute("SELECT count(*) FROM sources").fetchone()[0])  # type: ignore[index]
    shutil.rmtree(work, ignore_errors=True)
    for sid, when in (manifest.get("dropped") or {}).items():
        con.execute("INSERT OR REPLACE INTO dropped_sources VALUES (?, ?, ?)",
                    [sid, when, (manifest.get("dropped_states") or {}).get(sid)])  # fmt: skip
    # a source dropped before is back: so are its states' matcher rows (said by the addition that
    # brought it, even one not loaded because a later one read the source again)
    for layer in manifest.get("additions") or ():
        con.execute("DELETE FROM matcher_runs WHERE state IN (SELECT unnest(?::VARCHAR[]))",
                    [layer.get("matcher_again") or []])  # fmt: skip
    chain_of_title.sync_subtypes(con)
    if _withhold_restricted_docs(con, log):  # an export from before the rule
        # steps an interrupted pull stored from the rows just taken out are stored again
        done = {s for s in done if not s.startswith("step ")}
    steps: list[tuple[str, Any]] = [
        ("legal_lots", partial(legal_lots.store, con, log)),  # parcel_equity reads it
        ("other_interest", partial(other_interest.build, con, log)),  # and this
        ("unjoined_recorders", partial(store_unjoined, con, log)),  # and this
        *((t, partial(store_view, con, t, log, resume=True)) for t in STORED_VIEWS),
        ("bankruptcy_facts", partial(bankruptcy_facts.store, con, log)),
        ("docket_events", partial(docket_events.store, con, log)),
        ("listing_sites", partial(parcel_context.store, con, log)),
        ("recorder_coverage", partial(store_recorder_coverage, con)),
        ("leads", partial(store_leads, con, log)),
        ("judgments_ranked", partial(store_judgments, con, log)),
        ("court_judgments", partial(_store_court_judgments, con)),
        ("trust_facts", partial(build_trust_facts, con, log)),
        ("locators", partial(build_locators, con, log)),
    ]
    for step, run in steps:
        if f"step {step}" in done:
            continue
        start = time.monotonic()
        run()
        con.execute("INSERT INTO _pull_state VALUES (?)", [f"step {step}"])
        log(f"stored {step} ({time.monotonic() - start:.0f} s)")
    con.execute("DROP TABLE _pull_state")
    con.close()
    tmp.replace(db)
    mark.write_bytes(raw)
    unshared_path(db).unlink(missing_ok=True)  # the changes went with the index replaced
    shutil.rmtree(work, ignore_errors=True)
    return n


def _payoffs_mark(con: duckdb.DuckDBPyConnection) -> tuple[Any, ...]:
    """Changes when any payoff_links row does."""
    row = con.execute("SELECT count(*), bit_xor(hash(p)) FROM payoff_links p").fetchone()
    return tuple(row or ())


def refresh(
    db: Path,
    workers: int = 6,
    min_free_gb: float = 3.0,
    log: Any = print,
    source: Any = None,
    store: Any = None,
    share: Any = None,
) -> int:
    """The unattended cycle: pull the shared index if there is no local one, build from the
    bucket (changed sources, matcher output, supplements, then the watchlist), and when
    anything changed, compact and export. Stops before a step if free disk is under
    min_free_gb. Changes an earlier run did not get to export (refused, or cut off) are tried
    again (unshared_path). Returns 0, or 1 if it stopped or the export was refused."""
    import shutil

    from equity import watch

    def room(step: str) -> bool:
        free = shutil.disk_usage(db.parent if db.parent.exists() else Path(".")).free / 1e9
        if free < min_free_gb:
            log(f"refresh stopped before {step}: {free:.1f} GB free (< {min_free_gb})")
            return False
        return True

    # store: the lake bucket the build reads; share: where the index export is pulled from
    # and pushed to (config/index_store.yaml; the same store when a test passes one)
    if share is None:
        share = store if store is not None else (_index_store() if source is None else None)
    store = store if store is not None else (_store() if source is None else None)
    if not db.exists() and share is not None:
        if not room("pull"):
            return 1
        if stored_manifest(share) is None:
            log("no shared index to pull; building from scratch")
        else:  # a pull that fails stops here: an index built in its place would lack sources
            log(f"pulled {pull(share, db, Path('data/work/search_index_pull'), log)} sources")
    if not room("build"):
        return 1
    con = connect(db)
    remote = source is None
    owed = unshared_path(db)
    left = owed.read_text().strip() if owed.exists() else ""
    try:
        if remote:
            con.execute("LOAD httpfs")
            source = RemoteSource(store)
        known = {r[0] for r in con.execute("SELECT source_id FROM sources").fetchall()}
        paid = _payoffs_mark(con)
        done = build(con, source, workers=workers, remote=remote, log=log)
        dropped = known - {r[0] for r in con.execute("SELECT source_id FROM sources").fetchall()}
        states = index_matcher(con, source, log=log)
        supplements = index_supplements(con, source, log=log)
        watch.run(db, watch.WATCHLIST, watch.OUT, log=log, con=con)
        changed = bool(
            done or dropped or states or supplements or _payoffs_mark(con) != paid
        )  # its rule or config changed
        log(f"{len(done)} sources, {len(states)} matcher states, "
            f"{len(supplements)} supplement sources changed")  # fmt: skip
        if changed or left == "compact":
            owed.write_text("compact")
            if not room("compact"):
                return 1
            compact(con)
            left = "export"
            owed.write_text(left)
    finally:
        con.close()
    if left and share is not None:
        ro = connect(db, read_only=True)
        try:
            log(f"exported {export(ro, share, db.parent / 'search_index_export', log)} files")
        except ExportRefusedError as exc:
            log(str(exc))
            return 1
        finally:
            ro.close()
        # db is now the stored export: a later pull here need not download it again
        manifest_path(db).write_bytes(share.download(f"{SHARE_PREFIX}/manifest.json"))
        owed.unlink()
    return 0


def status(con: duckdb.DuckDBPyConnection) -> str:
    n = con.execute("SELECT count(*), max(indexed_at) FROM sources").fetchone()
    lines = [f"{n[0] if n else 0} sources indexed, last at {n[1] if n else None}"]
    for t in (*PER_SOURCE, "addresses", "word_sounds", "word_edits"):
        c = con.execute(f"SELECT count(*) FROM {t}").fetchone()  # noqa: S608
        lines.append(f"  {t:20} {c[0] if c else 0:>14,}")
    return "\n".join(lines)


def _index_store() -> Any:  # pragma: no cover - network
    from equity.r2_store import index_store

    return index_store()


def copy_index(src: Any, dst: Any, log: Any = print) -> int:
    """Copy the export at src to dst (moving it between stores), adding each part's SHA-256
    to the manifest when it lacks them. The manifest goes last, so a pull from dst never sees
    a manifest whose parts are not all there. Returns the number of parts copied."""
    manifest = json.loads(src.download(f"{SHARE_PREFIX}/manifest.json"))
    n = 0
    for layer in (manifest, *(manifest.get("additions") or ())):
        hashes: dict[str, str] = dict(layer.get("sha256") or {})
        for t, files in layer["tables"].items():
            for name in files:
                data = src.download(part_key(layer, t, name))
                got = hashlib.sha256(data).hexdigest()
                if hashes.setdefault(f"{t}/{name}", got) != got:
                    raise ValueError(f"{t}/{name} is not the part the export's manifest names")
                dst.upload(part_key(layer, t, name), data)
                n += 1
            log(f"copied {t}: {len(files)} parts")
        layer["sha256"] = hashes
        if layer is not manifest:  # what takes the addition back
            key = f"{SHARE_PREFIX}/{layer['folder']}/{index_additions.BEFORE}"
            dst.upload(key, src.download(key))
    dst.upload(f"{SHARE_PREFIX}/manifest.json",
               json.dumps(manifest, indent=1, sort_keys=True).encode())  # fmt: skip
    return n


def _store() -> Any:  # pragma: no cover - network
    from equity.lake_sync import DEFAULT_URL, Store

    return Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                 key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(prog="equity.search_index")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--lake", type=Path, default=LAKE)
    b.add_argument("--remote", action="store_true", help="read Parquet from object storage")
    # (one at least: a list that came out empty must not mean everything in storage)
    b.add_argument("--only", nargs="+")
    b.add_argument("--states", nargs="+")
    b.add_argument("--force", action="store_true")
    b.add_argument("--workers", type=int, default=8, help="sources fetched at once")
    c = sub.add_parser("compact")
    c.add_argument("--only", nargs="*", help="re-sort just these tables")
    sub.add_parser("status")
    sub.add_parser("leftovers", help="list rows of sources the index no longer has")
    e = sub.add_parser("export", help="upload the index to object storage (for other machines)")
    e.add_argument("--accept-losses", action="store_true", help="export even though the shared "
                   "index has sources or rows this one lacks (the owner's call)")  # fmt: skip
    sub.add_parser("copy-index", help="copy the export from the Supabase lake bucket to the "
                   "store config/index_store.yaml names (once, when moving it)")  # fmt: skip
    p = sub.add_parser("pull", help="replace the local index with the exported one "
                       "(skipped when it already is that export)")  # fmt: skip
    p.add_argument("--cache", type=Path, help="keep parts here and reuse unchanged ones "
                   "(for a machine that keeps its disk)")  # fmt: skip
    p.add_argument("--force", action="store_true", help="download even if current")
    r = sub.add_parser("refresh", help="pull if missing, build, compact and export if changed")
    r.add_argument("--workers", type=int, default=6)
    r.add_argument("--min-free-gb", type=float, default=3.0)
    args = ap.parse_args(argv)
    if args.cmd == "refresh":
        return refresh(args.db, args.workers, args.min_free_gb)
    if args.cmd == "copy-index":
        print(f"copied {copy_index(_store(), _index_store())} parts")
        return 0
    if args.cmd == "pull":
        n = pull(_index_store(), args.db, Path("data/work/search_index_pull"), cache=args.cache,
                 force=args.force)  # fmt: skip
        print(f"pulled {n} sources into {args.db}")
        return 0
    con = connect(args.db, read_only=args.cmd in ("status", "export", "leftovers"))
    if args.cmd == "build":
        if args.remote:
            con.execute("LOAD httpfs")
            source: Any = RemoteSource(_store())
        else:
            source = FileSource(args.lake)
        done = build(con, source, args.only, args.states, args.force,
                     workers=args.workers, remote=args.remote)  # fmt: skip
        print(f"{len(done)} sources (re)indexed")
        # --only and --states hold for every step: without them each source in storage whose
        # version changed is downloaded for its supplements
        mine = args.states or ({_state_of(s) for s in args.only} if args.only else None)
        matched = index_matcher(con, source, args.force, states=mine)
        print(f"{len(matched)} states' matcher output loaded")
        loaded = index_supplements(con, source, args.states, args.force, only=args.only)
        print(f"{len(loaded)} sources' supplements loaded")
        from equity import watch  # after every build: what is new on the watchlist

        watch.run(args.db, watch.WATCHLIST, watch.OUT, con=con)
    elif args.cmd == "compact":
        compact(con, args.only)
    elif args.cmd == "leftovers":
        left = leftovers(con)
        print(json.dumps(left, indent=1) if left else "no leftovers")
    elif args.cmd == "export":
        store = _index_store()
        n = export(con, store, Path("data/work/search_index_export"),
                   accept_losses=args.accept_losses)  # fmt: skip
        print(f"uploaded {n} files")
        manifest_path(args.db).write_bytes(store.download(f"{SHARE_PREFIX}/manifest.json"))
        unshared_path(args.db).unlink(missing_ok=True)
    print(status(con))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
