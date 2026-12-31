"""Derived facts of a match run: the `derived_fact` table (schema V0026; every fact defined in
docs/definitions.md "Derived facts"). Exact rules, no AI, no opinion words.

A derived fact is a number, date, yes/no or short text that anyone applying the written
definition to the same rows would get. Each row names its rule (rule_id, rule_version), the
subject it is about (and a related record when the fact is about a pair), the value, the
run's as_of date and the rows it used (citations). Thresholds, rankings and screens are not
here: they are saved searches over these rows (config/searches/, equity.rules.searches).

Runs from equity.matching.resolve.run after every step whose tables it reads: `debtors`,
`matches` and the people tables (resolve), `company_people` / `biz_key_id` (entities),
`deed_inst` / `deed_party` / `deed_lot` (transfers) and `mortgage_status` / `lien_status`
(equity, lien_status). A fact whose inputs the run does not have yields no rows.

Who a deed party is. A deed's grantor or grantee is a debt's debtor when the names agree (a
person name_key of two or more words, or the same organization name, as in .transfers; a
debtor's alias and joint names count, a trust's settlor does not) and the deed is tied to
the debtor in one of two ways, which the rule_id names:
  <fact>.matched_parcel  the deed's parcel is one the debtor is auto-matched to (confirmed)
  <fact>.same_county     the deed's parcel is in the debt's county
A pair that qualifies both ways is stated once, as matched_parcel. A court case's defendant
is tied to a deed's grantor the same way, with the case's county (the court case's
jurisdiction, else its judgment's, when a five-digit county FIPS). The federal civil file (FJC
IDB) prints the plaintiff's county, so its judgments and cases have one here only where the
United States is the plaintiff (resolve.IDB_COUNTY_SQL): the county is then the defendant's.

Scope: facts about the run's debts (every debtor instrument and judgment except foreclosure
notices, LIS_PENDENS), its recorded mortgages (lien_status), the people behind its debts,
the parcels matched to them and the deeds their debtors (or case defendants) granted.

Facts and how each is computed (days are calendar days, later date minus earlier date):
  deed_days_after_judgment   deed recording date minus the judgment's entry date, for debts
                             whose source's kind has legal_form court_judgment; per deed and
                             judgment, the grantor being the judgment's debtor
  deed_days_after_suit_filed deed recording date minus the case's earliest filed_on, the
                             grantor being a defendant (or debtor) of the case
  deed_consideration         the deed's consideration as loaded (no row when none)
  grantee_shares_mailing_address  yes when a grantee's address and a grantor's address have
                             the same street line (review.street_norm) and ZIP; no row unless
                             both sides have one
  grantee_shares_surname     yes when a person grantee's surname is a person grantor's; the
                             surname is the text before the first comma (letters only), or,
                             without a comma, the first word for a source that prints LAST
                             FIRST, the last word for FIRST LAST and none for a source whose
                             order varies (comma_only; config/derived_facts.yaml
                             deed_name_order; suffixes and filler words dropped). No row for a
                             source not listed, or unless both sides name a person
  grantor_holds_grantee_registry_role  the registry role (as the registry stores it) that a
                             role holder with a grantor's person name_key holds in a company
                             grantee (same org key as entities.biz_key_id), the role's
                             valid_from on or before the deed and valid_to empty or after it;
                             one row per company and role
  grantee_company_age_days   deed recording date minus a company grantee's earliest registry
                             formed_on
  grantor_still_mailing_address  yes when an owner listed for the deed's parcel by a snapshot
                             first observed after the deed has a mailing address equal to a
                             grantor's address; no row unless both are known
  lien_age_days              as_of minus the debt's recording or entry date (the earliest when
                             several), and for each lien_status mortgage its recording date
  lis_pendens_age_days       as_of minus a debtor's LIS_PENDENS recording date (the earliest
                             when several), released or not; no case activity is loaded
  days_past_maturity         as_of minus the maturity date on a lien_status mortgage (negative
                             before it); no row when none is printed
  deed_out_days_after_lien   per debt and parcel: the first deed recorded on or after the
                             debt in which the debtor is a grantor of that parcel, minus the
                             debt's date
  release_after_deed_out     for that deed: yes when a release (instrument_ref 'releases', a
                             recorded citation) or a satisfaction or vacatur of the debt is
                             dated after it; no when the debt has none, or only earlier ones.
                             No row when the debt's source has no released debt in the run
                             (releases not loaded), or when the debt is released by a record
                             with no date
  new_mortgage_after_deed_out  the lender names ('; ' between several) of the first MORTGAGE or
                             DEED_OF_TRUST recorded on that parcel after that deed, from the
                             run's mortgage sources; no row when none
  lien_recorded_during_debtor_ownership  per debt and parcel where the debtor is a grantee: yes
                             when the debt's date falls on or after a deed into the debtor and
                             before the first later deed in which the debtor is a grantor
  residential_parcels_owned  per person (people.person_id): parcels linked by an auto match, or
                             through a company linked by an auto rule (entities), whose land
                             use code is residential under config/derived_facts.yaml
                             residential_land_use (a parcel is residential when any listed
                             source's code for it matches); counted only over parcels with a
                             code from a listed source that its code table defines (see
                             parcel_land_use below), no row when there are none
  homestead_exemption_parcels  of those, parcels whose latest assessment year with a homestead
                             value says homestead; no row unless every one has a value
  homestead_exemption_on_parcel  per parcel linked to a person that way (any land use): yes
                             when its latest assessment year with a homestead value says
                             homestead; no row when no year has a value
  owner_mailing_address_is_situs  per parcel linked to a person that way: yes when a roll
                             owner listed for it has a mailing address with the parcel's situs
                             street line and ZIP; no when none of its owners with a mailing
                             address does; no row without a situs or any owner mailing address
  parcel_census_tract        per parcel linked to a person that way: the 2020 census tract
                             (11-digit GEOID) the Census geocoder (equity.geocode) places the
                             parcel's situs address in; only when the parcel has one situs
                             address, the geocoder matched it, and the matched county is the
                             parcel's own county (its id before '-')
  nearest_power_plant_km     per parcel placed that way: great-circle km from the geocoded
                             point to the nearest EIA-860 plant (facility, power_plant) within
                             100 km; no row when none is that close
  parcel_tract_in_qoz_2027   per parcel with a parcel_census_tract: yes when that tract GEOID is
                             on Treasury's list of Qualified Opportunity Zones designated for
                             2027 (area_fact qoz_designated, vintage qoz_2027, 2020 tracts); no
                             when it is not; no rows when the lake has no copy of the list
  counties_with_parcels      distinct county prefixes (parcel id before '-') of those parcels
  judgments_against / judgments_satisfied  per person: debts with legal_form court_judgment
                             naming one of the person's parties; of those, released,
                             satisfied or vacated (equity.matching.claim_events: the docket's
                             events and filings, instrument_ref releases, and recorded
                             citations under config/claim_citations.yaml)
  judgments_assigned / judgments_renewed  of those, the ones a record says were assigned to a
                             new holder, or renewed or revived (claim_events); zero says only
                             that no such record is loaded
  days_since_last_satisfaction  as_of minus the latest dated release or satisfaction of them
  co_owner_on_same_judgment  per auto-matched parcel and court judgment: yes when every owner
                             name of the parcel (each joint name of a split owner string) is a
                             debtor name of the judgment; no row when an owner name is a single
                             word
  lender_related_to_debtor   per recorded mortgage on a debtor's auto-matched parcel and that
                             debtor: how a lender of the mortgage is tied to the debtor
                             ('; ' between several): debtor_name (the debtor's own
                             organization name, or person name key of two or more words),
                             debtor_company (a company an auto rule links the debtor to,
                             entities.debtor_companies); no row when neither
  judgment_recorded_in_parcel_county  per court judgment and auto-matched parcel, where the
                             judgment's source loads land-record filings for the parcel's
                             county: whether a docketing, certified copy, abstract,
                             certificate, transcript, renewal, revival or registration of it
                             is recorded there (RECORDING_KINDS); other counties: yes where
                             a recorded judgment names its case (the case's only judgment,
                             instrument_case), else no row
  parcel_acquired_days_after_judgment_recorded  per judgment and parcel: days from the
                             judgment's first recording in the parcel's county (as in
                             judgment_recorded_in_parcel_county) to the earliest deed on or
                             after it with the judgment's debtor as grantee
  deed_between_judgment_filings  per deed the judgment's debtor granted in a county where the
                             judgment is recorded more than once: days from the recording before
                             the deed to the deed, when the deed falls strictly between two
                             successive recordings (no lapse period is applied)
  lien_recorded_days_before_petition  per debt and bankruptcy case of its debtor
                             (bankruptcy_flags, a name match): petition filed_on minus the debt's
                             date (negative when the debt came after the petition)
  deed_days_before_petition  per deed the debtor granted and bankruptcy case: petition filed_on
                             minus the deed's recording date
  counties_with_judgment_recorded  per person with a judgment from a source that loads
                             land-record filings, or with a judgment recorded through a case
                             link: distinct counties where one of their judgments is recorded
  holder_registry_status     per claim and registry entity: when its creditor of record's
                             organization name key names exactly one entity of the run's
                             registries, that entity's status as printed, lower case
  lender_registry_status     per recorded mortgage on a debtor's auto-matched parcel and
                             registry entity: when a lender's organization name key names
                             exactly one entity of the run's registries (FDIC institutions
                             included), that entity's status as printed, lower case
  mortgage_later_instrument  per lien_status mortgage and each instrument that cites it with
                             a ref type that does not close it (LATER_REF_TYPES: partial
                             release, assignment, modification, extension, subordination,
                             correction, re-recording, substitute trustee): the ref type
  lis_pendens_names_prior_holder  per lis pendens (auto-matched to a parcel through its debtor)
                             and earlier claim on the same parcel whose creditor, or earlier
                             mortgage whose lender or an assignee, has the name of a party on
                             the lis pendens other than that debtor: days from the earlier
                             instrument to the lis pendens; rule_id ends with its doc_type
  mers_named                 per lien_status mortgage whose lender, or an assignor or assignee
                             of an assignment citing it (instrument_ref assigns), is named
                             MORTGAGE ELECTRONIC REGISTRATION... or MERS: those roles ('; ')
  assignment_names_assignee  per mortgage and assignment citing it: whether the assignment has
                             a party in role assignee
  release_party_in_assignment_chain  per released mortgage that has assignments: whether the
                             matched release's lender-role name (name key of two or more
                             words) is the mortgage's lender or an assignee of one of them;
                             no row when the release names no lender
  same_lender_mortgage_days_from_release  per released lien_status mortgage: the later
                             MORTGAGE or DEED_OF_TRUST on one of its lots whose lender has the
                             key of one of its lenders (organization name, or person name key
                             of two or more words), the one recorded nearest the release;
                             its recording date minus the release's (negative when recorded
                             before the release)
  company_formed_after_debt  per debt and registry entity formed after the debt's date: the
                             formation date minus the debt's date, when a person who runs the
                             debtor's own registry entity runs the new one under the same name
                             key (two or more words) at the same address or building
                             (.shared_officer), or the person debtor runs it, linked by the
                             auto rule person_officer_address (.debtor_officer); "runs" is a
                             member, manager, officer or director role (CONTROL_ROLES), never
                             an agent or organizer
  debtor_address_at_company_parcel  per debtor party and parcel: yes when the debtor's own
                             address (street line and ZIP) is the situs address of a parcel
                             owned by one of the debtor's companies (auto rule); no row
                             otherwise
  grantee_resold_days_after  per deed a debtor granted: the first later deed of the same
                             parcel in which one of its grantees (organization name, or person
                             name key of two or more words) is a grantor; days between them
  company_control_people     per registry entity linked to a debtor by an auto rule: distinct
                             person name keys (two or more words) the registry lists in a
                             member, manager, officer or director role; no row when none
  obligor_class              per debtor party that is not a person: the first class in
                             config/derived_facts.yaml obligor_class (public, religious,
                             nonprofit) whose pattern is found in its name in upper case; no
                             row when none
  owner_tenancy              per auto-matched parcel: the form of ownership its owner string
                             states (equity.matching.names.TENANCY: entireties,
                             joint_survivorship, in_common, life_estate, community, spouses),
                             as the record says it; no row when the string states none
  owner_sources_disagree     per matched parcel listed by two or more owner sources: yes when
                             the sources' sets of current (not superseded) owner names differ
                             (person name_key, organization name)
  name_frequency_in_state    per debtor party: distinct parties in every source the run reads
                             with the same person name_key (two or more words) or organization
                             name, itself included
  instrument_unmatched       per debt instrument: yes when no instrument_parcel row and no
                             match (any rule, any decision) ties it to a parcel
  mortgage_same_day_as_deed_to_borrower  per lien_status mortgage and DEED recorded the same
                             day on one of its lots to a grantee with the name (person
                             name_key, organization name) of one of its borrowers: yes; the
                             deed related, citations the mortgage, the deed, the lot. The
                             record's pattern of a loan that paid for the land; no row otherwise
  release_matches_no_lien    per RELEASE instrument of the run's debt and mortgage sources
                             that is the matched release of no lien_status row and of no debt
                             (instrument_ref releases, claim events): yes, one row per
                             instrument it cites (related, when it cites one); rule_id ends
                             with cites_none, cites_loaded (the cited instrument is in the
                             run's sources) or cites_unloaded. Matched releases get no row
  days_to_surplus_deadline   per forced_sale: the surplus claim deadline the source prints
                             (deadline_basis document) minus as_of
  winning_bid_minus_debt     per forced_sale naming the lien it enforced: the winning bid
                             minus that lien's lien_status amount, else its principal
  surplus_minus_junior_liens per forced_sale naming the enforced lien, its parcel and its
                             date: the surplus minus the amounts of the lien_status liens on
                             the parcel recorded after the enforced lien and on or before the
                             sale and not released on or before it; no row when one of them
                             states no amount
  junior_liens_without_surplus_claim  per such sale whose source prints surplus claims: the
                             junior liens no printed claim rests on (surplus_claim.basis_uid)

Not computed yet, for want of data (see NOT_YET).

as_of is the latest recording or entry date among the run's debts, deeds and recorded
mortgages (the records are complete to then), so a re-run on the same lake gives the same
rows. run_id: rule, version, as_of and a digest of the sources the run reads. row_id: a
digest of the run, rule, fact, subject, related record and text value.

Output: derived_fact.parquet in the run's derived folder (git-ignored: it names parties by id),
and parcel_land_use.parquet: each parcel linked to a person at confirmed level, with each
listed owner source's land use code that its code table defines (config/derived_facts.yaml
residential_land_use): the code, residential yes/no under that table, manufactured_home yes
where the table defines the code as a manufactured or mobile home (else null, never no), and
the table's citation. A code the table does not define has no row (unknown).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from equity import owner_dates
from equity.config import _load
from equity.matching import claim_events
from equity.matching.resolve import (
    IDB_COURTS,
    MILLER_ACT,
    STOP,
    UNITED_STATES_KEYS,
    _q,
    _table_exists,
    _view,
    debt_kinds,
    drop_tables,
    kind_attributes,
    restricted_filter,
)

RULE_ID = "derived_facts"
# 2: residential land use per owner source from code tables (published / manufactured_home),
# parcel_land_use output. 3: a federal civil suit's county is used only where the United
# States is the plaintiff; an owner list older than the day we read it counts from its own date.
RULE_VERSION = "3"
TABLES = ("derived_fact", "parcel_land_use")
CONFIG = "derived_facts.yaml"

# Facts in docs/definitions.md this module cannot compute yet, and the data each needs.
NOT_YET = {
    "index_document_mismatch": "no document images or OCR text are loaded",
}

V = "VARCHAR"
CASE_COLS = {"case_uid": V, "source_id": V, "filed_on": "DATE", "jurisdiction": V,
             "nature_of_suit": V}  # fmt: skip
PARCEL_COLS = {"parcel_uid": V, "source_id": V, "land_use_code": V,
               "superseded_at": "TIMESTAMPTZ"}  # fmt: skip
SNAP_COLS = {"parcel_uid": V, "party_id": V, "source_id": V, "observed_on": "DATE",
             "superseded_at": "TIMESTAMPTZ"}  # fmt: skip
ROLE_COLS = {"sos_id": V, "party_id": V, "role": V, "valid_from": "DATE", "valid_to": "DATE"}
BIZ_COLS = {"sos_id": V, "formed_on": "DATE"}
ADDR_COLS = {"address_id": V, "line1": V, "zip5": V}
MATURITY_COLS = {"instrument_uid": V, "maturity_date": "DATE"}
SALE_COLS = {"sale_uid": V, "source_id": V, "sale_type": V, "parcel_uid": V,
             "foreclosed_uid": V, "scheduled_on": "DATE", "held_on": "DATE",
             "winning_bid": "DOUBLE", "surplus_amount": "DOUBLE",
             "surplus_claim_deadline": "DATE", "deadline_basis": V,
             "superseded_at": "TIMESTAMPTZ"}  # fmt: skip
SURPLUS_CLAIM_COLS = {"sale_uid": V, "source_id": V, "basis_uid": V,
                      "superseded_at": "TIMESTAMPTZ"}  # fmt: skip
SITUS_COLS = {"parcel_uid": V, "situs_address_id": V, "superseded_at": "TIMESTAMPTZ"}
GEO_COLS = {"address_id": V, "match": V, "county_fips": V, "tract_geoid": V, "lon": "DOUBLE",
            "lat": "DOUBLE"}  # fmt: skip
FAC_COLS = {"facility_uid": V, "facility_kind": V, "latitude": "DOUBLE", "longitude": "DOUBLE",
            "superseded_at": "TIMESTAMPTZ"}  # fmt: skip
# National inputs read whenever the lake has them: the Census geocoder's answers
# (equity.geocode), the EIA-860 plants and Treasury's Opportunity Zone list.
GEOCODER = ("us.census.geocoder", "address_geocode")
PLANTS = ("us.eia.form860", "facility")
QOZ = ("us.treasury.qoz_2027", "area_fact")
QOZ_COLS = {"geo_type": V, "geoid": V, "measure": V, "value": "DOUBLE", "vintage": V,
            "source_record_id": V, "superseded_at": "TIMESTAMPTZ"}  # fmt: skip
NAME_ORDERS = ("last_first", "first_last", "comma_only")


@dataclass(frozen=True)
class LandUseTable:
    """One owner source's reading of its land use codes (full-match regular expressions):
    which codes are dwellings, which the publisher defines as manufactured or mobile homes,
    which codes the cited table defines at all (None: every code), and the table cited."""

    residential: str
    manufactured_home: str | None = None
    published: str | None = None
    table: str | None = None


LAND_USE_KEYS = {"residential", "manufactured_home", "published", "table"}


def land_use_tables(config_dir: Path | None = None) -> dict[str, LandUseTable]:
    """Owner source -> LandUseTable from config/derived_facts.yaml residential_land_use. An
    entry is a pattern (every code classified) or a mapping with residential and table, and
    optionally manufactured_home and published."""
    data = _load(CONFIG, config_dir)
    out: dict[str, LandUseTable] = {}
    for key, v in (data.get("residential_land_use") or {}).items():
        src = str(key)
        if isinstance(v, str):
            out[src] = LandUseTable(v)
            continue
        if not isinstance(v, dict):
            raise ValueError(f"{CONFIG}: residential_land_use.{src} must be a pattern or a mapping")
        unknown = sorted(set(v) - LAND_USE_KEYS)
        if unknown:
            raise ValueError(f"{CONFIG}: residential_land_use.{src}: unknown keys {unknown}")
        if not isinstance(v.get("residential"), str) or not isinstance(v.get("table"), str):
            raise ValueError(
                f"{CONFIG}: residential_land_use.{src} needs residential and table (its code table)"
            )
        opt = {k: str(v[k]) if v.get(k) is not None else None
               for k in ("manufactured_home", "published")}  # fmt: skip
        out[src] = LandUseTable(str(v["residential"]), opt["manufactured_home"],
                                opt["published"], str(v["table"]))  # fmt: skip
    return out


def classifications(config_dir: Path | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """(owner source -> residential land use code pattern, deed source -> name order) from
    config/derived_facts.yaml. Patterns are full-match regular expressions."""
    data = _load(CONFIG, config_dir)
    res = {k: t.residential for k, t in land_use_tables(config_dir).items()}
    order = {str(k): str(v) for k, v in (data.get("deed_name_order") or {}).items()}
    bad = sorted(k for k, v in order.items() if v not in NAME_ORDERS)
    if bad:
        raise ValueError(f"{CONFIG}: deed_name_order must be one of {NAME_ORDERS}: {bad}")
    return res, order


def obligor_classes(config_dir: Path | None = None) -> list[tuple[str, str]]:
    """(class, pattern) in order from config/derived_facts.yaml obligor_class: regular
    expressions searched in an organization debtor's name in upper case."""
    data = _load(CONFIG, config_dir)
    return [(str(k), str(v)) for k, v in (data.get("obligor_class") or {}).items()]


def obligor_sql(patterns: list[tuple[str, str]]) -> str:
    """OBLIGOR_SQL for the (class, pattern) pairs, in order."""
    whens = [f"WHEN regexp_matches(name, {_q(p)})" for _, p in patterns]
    return OBLIGOR_SQL.format(
        classes=" ".join(f"{w} THEN {_q(c)}" for w, (c, _) in zip(whens, patterns, strict=True)),
        orders=" ".join(f"{w} THEN {i}" for i, w in enumerate(whens)),
    )


def run_id(as_of: dt.date | None, sources: Iterable[str]) -> str:
    digest = hashlib.sha256("\n".join(sorted(set(sources))).encode()).hexdigest()[:12]
    return f"{RULE_ID}@{RULE_VERSION}:{as_of or 'none'}:{digest}"


ROWS_SQL = """
CREATE OR REPLACE TEMP TABLE df_rows (rule_id VARCHAR, subject_kind VARCHAR, subject_id VARCHAR,
    related_kind VARCHAR, related_id VARCHAR, fact VARCHAR, value_num DOUBLE,
    value_bool BOOLEAN, value_date DATE, value_text VARCHAR, citations VARCHAR[]);
-- Who a name is, for joining parties: an organization by its normalized name, a person by a
-- name_key of two or more words; NULL otherwise (a surname alone names no one).
CREATE OR REPLACE MACRO df_who(kind, key, org) AS CASE
    WHEN coalesce(kind, '') = 'org'
    THEN CASE WHEN coalesce(org, '') <> '' THEN 'o:' || org END
    WHEN name_words(coalesce(key, '')) >= 2 THEN 'p:' || key END;
"""

DEBT_SQL = """
CREATE OR REPLACE TEMP TABLE df_debt AS
SELECT d.instrument_uid AS debt_uid,
       CASE WHEN bool_or(d.doc_type = 'COURT_JUDGMENT') THEN 'judgment'
            ELSE 'instrument' END AS debt_kind,
       min(d.source_id) AS source_id, min(d.recorded_on) AS debt_on,
       bool_or(d.released) AS released, min(k.legal_form) AS legal_form,
       false AS assigned, false AS renewed
FROM debtors d LEFT JOIN df_kind k ON k.source_id = d.source_id
WHERE coalesce(d.doc_type, '') <> 'LIS_PENDENS'
GROUP BY d.instrument_uid;
CREATE OR REPLACE TEMP TABLE df_release (debt_uid VARCHAR, release_uid VARCHAR,
                                         released_on DATE);
INSERT INTO df_release
SELECT r.to_uid, r.from_uid, i.recorded_on
FROM (SELECT DISTINCT from_uid, to_uid FROM d_ref WHERE ref_type = 'releases') r
LEFT JOIN (SELECT instrument_uid, min(recorded_on) AS recorded_on FROM d_inst GROUP BY 1) i
       ON i.instrument_uid = r.from_uid
WHERE r.to_uid IN (SELECT debt_uid FROM df_debt);
-- The names each debt's debtor goes by (its own, an alias, each joint name; not a trust's).
CREATE OR REPLACE TEMP TABLE df_debtor AS
SELECT DISTINCT party_id, instrument_uid AS debt_uid, county,
       df_who(party_kind, name_key, org_name_norm) AS who
FROM debtors
WHERE NOT starts_with(party_id, 'owner-of:')
  AND coalesce(name_variant, '') NOT IN ('trust', 'estate')
  AND instrument_uid IN (SELECT debt_uid FROM df_debt)
  AND df_who(party_kind, name_key, org_name_norm) IS NOT NULL;
CREATE OR REPLACE TEMP TABLE df_auto AS
SELECT DISTINCT debtor_party_id AS party_id, parcel_uid FROM matches
WHERE decision = 'auto' AND parcel_uid IS NOT NULL;
"""

# What happened to each debt after it arose (equity.matching.claim_events): a satisfaction,
# vacatur or cited release counts as a release (instrument_ref releases and lien-list marks are
# already read above), an assignment or a renewal is kept on the debt.
CLAIM_SQL = """
INSERT INTO df_release
SELECT DISTINCT uid, from_uid, event_on FROM df_claim
WHERE kind = 'released' AND origin NOT IN ('instrument_ref', 'doc_type_raw')
  AND uid IN (SELECT debt_uid FROM df_debt);
UPDATE df_debt SET released = true
WHERE NOT coalesce(released, false)
  AND debt_uid IN (SELECT uid FROM df_claim WHERE kind = 'released');
UPDATE df_debt SET assigned = true
WHERE debt_uid IN (SELECT uid FROM df_claim WHERE kind = 'assigned');
UPDATE df_debt SET renewed = true
WHERE debt_uid IN (SELECT uid FROM df_claim WHERE kind = 'renewed');
"""

DEED_SQL = """
CREATE OR REPLACE TEMP TABLE df_deed AS
SELECT instrument_uid AS deed_uid, min(source_id) AS source_id, min(recorded_on) AS deed_on,
       max(consideration) AS consideration
FROM deed_inst GROUP BY 1;
CREATE OR REPLACE TEMP TABLE df_deed_name AS
SELECT DISTINCT g.instrument_uid AS deed_uid, g.role, l.parcel_uid,
       split_part(l.parcel_uid, '-', 1) AS county,
       df_who(g.party_kind, g.name_key, g.org_name_norm) AS who
FROM deed_party g JOIN deed_lot l USING (instrument_uid)
WHERE df_who(g.party_kind, g.name_key, g.org_name_norm) IS NOT NULL;
-- Every deed a debt's debtor is a grantor or grantee of, and how the deed is tied to it.
CREATE OR REPLACE TEMP TABLE df_link AS
SELECT debt_uid, deed_uid, role, parcel_uid, min(link) AS link FROM (
    SELECT o.debt_uid, n.deed_uid, n.role, n.parcel_uid, 'same_county' AS link
    FROM df_debtor o JOIN df_deed_name n ON n.who = o.who AND n.county = o.county
    UNION ALL
    SELECT o.debt_uid, n.deed_uid, n.role, n.parcel_uid, 'matched_parcel'
    FROM df_debtor o JOIN df_auto a ON a.party_id = o.party_id
    JOIN df_deed_name n ON n.parcel_uid = a.parcel_uid AND n.who = o.who)
GROUP BY ALL;
CREATE OR REPLACE TEMP TABLE df_scope (deed_uid VARCHAR);
INSERT INTO df_scope SELECT DISTINCT deed_uid FROM df_link WHERE role = 'grantor';
"""

SUIT_SQL = f"""
CREATE OR REPLACE TEMP TABLE df_case AS
WITH c AS (
    SELECT case_uid, min(filed_on) AS filed_on,
           min(jurisdiction) FILTER (WHERE regexp_full_match(coalesce(jurisdiction, ''),
                                                             '[0-9]{{5}}')) AS county
    FROM df_case_v GROUP BY case_uid
), j AS (
    SELECT case_uid, min(jurisdiction) AS county FROM df_judg_v
    WHERE regexp_full_match(coalesce(jurisdiction, ''), '[0-9]{{5}}') GROUP BY case_uid
)
SELECT c.case_uid, c.filed_on, coalesce(c.county, j.county) AS county
FROM c LEFT JOIN j USING (case_uid) WHERE c.filed_on IS NOT NULL;
-- A federal civil case's county is the plaintiff's unless the United States is the plaintiff.
UPDATE df_case SET county = NULL
WHERE case_uid IN (SELECT case_uid FROM df_case_v
                   WHERE source_id IN ({", ".join(_q(s) for s in IDB_COURTS)}))
  AND NOT EXISTS (
      SELECT 1 FROM df_cp_v cp JOIN df_cparty_v p ON p.party_id = cp.party_id
      WHERE cp.case_uid = df_case.case_uid AND cp.role = 'creditor'
        AND name_key(p.raw_name) IN ({", ".join(_q(k) for k in UNITED_STATES_KEYS)})
        AND NOT EXISTS (SELECT 1 FROM df_case_v k WHERE k.case_uid = cp.case_uid
                        AND k.nature_of_suit = '{MILLER_ACT}'));
CREATE OR REPLACE TEMP TABLE df_defendant AS
SELECT DISTINCT cp.case_uid, cp.party_id,
       df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm) AS who
FROM df_cp_v cp JOIN df_cparty_v p ON p.party_id = cp.party_id
WHERE cp.role IN ('defendant', 'debtor')
  AND df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm) IS NOT NULL
  AND cp.case_uid IN (SELECT case_uid FROM df_case);
CREATE OR REPLACE TEMP TABLE df_suit_link AS
SELECT case_uid, deed_uid, min(link) AS link FROM (
    SELECT f.case_uid, n.deed_uid, 'same_county' AS link
    FROM df_defendant f JOIN df_case c USING (case_uid)
    JOIN df_deed_name n ON n.who = f.who AND n.county = c.county AND n.role = 'grantor'
    UNION ALL
    SELECT f.case_uid, n.deed_uid, 'matched_parcel'
    FROM df_defendant f JOIN df_auto a ON a.party_id = f.party_id
    JOIN df_deed_name n ON n.parcel_uid = a.parcel_uid AND n.who = f.who
                       AND n.role = 'grantor')
GROUP BY ALL;
INSERT INTO df_scope SELECT DISTINCT deed_uid FROM df_suit_link
WHERE deed_uid NOT IN (SELECT deed_uid FROM df_scope);
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.deed_days_after_suit_filed.' || s.link AS rule_id,
       'instrument' AS subject_kind, s.deed_uid AS subject_id, 'case' AS related_kind,
       s.case_uid AS related_id, 'deed_days_after_suit_filed' AS fact,
       date_diff('day', c.filed_on, e.deed_on) AS value_num,
       [s.deed_uid, s.case_uid] AS citations
FROM df_suit_link s JOIN df_case c USING (case_uid) JOIN df_deed e USING (deed_uid);
"""  # noqa: S608 - both lists are constants

TRANSFER_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.deed_days_after_judgment.' || min(k.link) AS rule_id,
       'instrument' AS subject_kind, k.deed_uid AS subject_id, d.debt_kind AS related_kind,
       d.debt_uid AS related_id, 'deed_days_after_judgment' AS fact,
       date_diff('day', d.debt_on, e.deed_on) AS value_num,
       [k.deed_uid, d.debt_uid] AS citations
FROM df_link k JOIN df_debt d USING (debt_uid) JOIN df_deed e USING (deed_uid)
WHERE k.role = 'grantor' AND d.legal_form = 'court_judgment' AND d.debt_on IS NOT NULL
GROUP BY k.deed_uid, d.debt_kind, d.debt_uid, d.debt_on, e.deed_on;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.deed_consideration' AS rule_id, 'instrument' AS subject_kind,
       deed_uid AS subject_id, 'deed_consideration' AS fact, consideration AS value_num,
       [deed_uid] AS citations
FROM df_deed WHERE consideration IS NOT NULL AND deed_uid IN (SELECT deed_uid FROM df_scope);
-- The scoped deeds' parties as printed, with their addresses.
CREATE OR REPLACE TEMP TABLE df_deed_pty AS
WITH ip AS MATERIALIZED (  -- the scoped deeds first: a city's parties do not fit in memory
    SELECT DISTINCT instrument_uid, role, party_id FROM t_ip
    WHERE role IN ('grantor', 'grantee') AND instrument_uid IN (SELECT deed_uid FROM df_scope)
), p AS MATERIALIZED (
    SELECT party_id, raw_name, party_kind, address_id FROM t_party
    WHERE party_id IN (SELECT party_id FROM ip)
)
SELECT DISTINCT ip.instrument_uid AS deed_uid, ip.role, p.party_id, p.raw_name, p.party_kind,
       e.source_id,
       CASE WHEN street_norm(a.line1) <> '' AND a.zip5 IS NOT NULL
            THEN street_norm(a.line1) || '|' || a.zip5 END AS addr_key
FROM ip JOIN p ON p.party_id = ip.party_id
JOIN df_deed e ON e.deed_uid = ip.instrument_uid
LEFT JOIN df_deed_addr a ON a.address_id = p.address_id;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.grantee_shares_mailing_address' AS rule_id,
       'instrument' AS subject_kind, deed_uid AS subject_id,
       'grantee_shares_mailing_address' AS fact, list_has_any(ga, ea) AS value_bool,
       [deed_uid] AS citations
FROM (SELECT deed_uid,
             list(DISTINCT addr_key) FILTER (WHERE role = 'grantor' AND addr_key IS NOT NULL)
                 AS ga,
             list(DISTINCT addr_key) FILTER (WHERE role = 'grantee' AND addr_key IS NOT NULL)
                 AS ea
      FROM df_deed_pty GROUP BY deed_uid)
WHERE len(ga) > 0 AND len(ea) > 0;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.grantee_shares_surname' AS rule_id, 'instrument' AS subject_kind,
       deed_uid AS subject_id, 'grantee_shares_surname' AS fact,
       list_has_any(gs, es) AS value_bool, [deed_uid] AS citations
FROM (SELECT p.deed_uid,
             list(DISTINCT df_surname(p.raw_name, o.name_order))
                 FILTER (WHERE p.role = 'grantor') AS gs,
             list(DISTINCT df_surname(p.raw_name, o.name_order))
                 FILTER (WHERE p.role = 'grantee') AS es
      FROM df_deed_pty p JOIN df_name_order o ON o.source_id = p.source_id
      WHERE coalesce(p.party_kind, '') <> 'org' AND name_words(name_key(p.raw_name)) >= 2
        AND df_surname(p.raw_name, o.name_order) IS NOT NULL
      GROUP BY p.deed_uid)
WHERE len(gs) > 0 AND len(es) > 0;
"""

SURNAME_MACRO = """
CREATE OR REPLACE MACRO df_name_words(raw) AS list_filter(string_split(trim(regexp_replace(
    upper(coalesce(raw, '')), '[^A-Z ]+', ' ', 'g')), ' '),
    lambda w: w <> '' AND w NOT IN ({stop}, 'V'));
CREATE OR REPLACE MACRO df_surname(raw, name_order) AS CASE
    WHEN contains(coalesce(raw, ''), ',')
    THEN nullif(regexp_replace(upper(split_part(raw, ',', 1)), '[^A-Z]', '', 'g'), '')
    WHEN name_order = 'last_first' THEN df_name_words(raw)[1]
    WHEN name_order = 'first_last' THEN df_name_words(raw)[-1] END;
"""

STILL_MAILING_SQL = """
INSERT INTO df_rows BY NAME
WITH g AS (SELECT DISTINCT deed_uid, addr_key FROM df_deed_pty
           WHERE role = 'grantor' AND addr_key IS NOT NULL),
lot AS (SELECT DISTINCT l.instrument_uid AS deed_uid, l.parcel_uid, e.deed_on
        FROM deed_lot l JOIN df_deed e ON e.deed_uid = l.instrument_uid
        WHERE l.instrument_uid IN (SELECT deed_uid FROM g)),
-- a list of config/owner_list_dates.yaml counts from its own date, not the day we read it
snap AS (SELECT DISTINCT s.parcel_uid, coalesce(c.own_date, y.own_date, s.observed_on)
                AS observed_on, a.addr_key
         FROM df_snap s JOIN o_party p ON p.party_id = s.party_id
         LEFT JOIN df_list_date y ON y.source_id = s.source_id AND y.county = ''
         LEFT JOIN df_list_date c ON c.source_id = s.source_id
             AND c.county = left(s.parcel_uid, 5)
         JOIN addr a ON a.address_id = p.address_id
         WHERE a.addr_key IS NOT NULL AND s.observed_on IS NOT NULL
           AND s.parcel_uid IN (SELECT parcel_uid FROM lot)),
after AS (SELECT lot.deed_uid, lot.parcel_uid, snap.addr_key
          FROM lot JOIN snap ON snap.parcel_uid = lot.parcel_uid
                            AND snap.observed_on > lot.deed_on)
SELECT 'derived_facts.grantor_still_mailing_address' AS rule_id,
       'instrument' AS subject_kind, x.deed_uid AS subject_id, 'parcel' AS related_kind,
       x.parcel_uid AS related_id, 'grantor_still_mailing_address' AS fact,
       bool_or(g.addr_key IS NOT NULL) AS value_bool, [x.deed_uid, x.parcel_uid] AS citations
FROM after x LEFT JOIN g ON g.deed_uid = x.deed_uid AND g.addr_key = x.addr_key
GROUP BY x.deed_uid, x.parcel_uid;
"""

REGISTRY_SQL = """
CREATE OR REPLACE TEMP TABLE df_grantee_biz AS
SELECT DISTINCT ge.instrument_uid AS deed_uid, b.sos_id
FROM deed_party ge JOIN biz_key_id i ON i.org_key = ge.org_name_norm
JOIN biz b ON b.sos_id = i.sos_id
WHERE ge.role = 'grantee' AND ge.party_kind = 'org' AND coalesce(ge.org_name_norm, '') <> ''
  AND ge.instrument_uid IN (SELECT deed_uid FROM df_scope);
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.grantor_holds_grantee_registry_role' AS rule_id,
       'instrument' AS subject_kind, gb.deed_uid AS subject_id, 'business' AS related_kind,
       gb.sos_id AS related_id, 'grantor_holds_grantee_registry_role' AS fact,
       c.role AS value_text, [gb.deed_uid, gb.sos_id, min(c.party_id)] AS citations
FROM df_grantee_biz gb JOIN df_deed e ON e.deed_uid = gb.deed_uid
JOIN company_people c ON c.sos_id = gb.sos_id
JOIN deed_party gr ON gr.instrument_uid = gb.deed_uid AND gr.role = 'grantor'
                  AND coalesce(gr.party_kind, '') <> 'org' AND gr.name_key = c.name_key
JOIN df_role r ON r.sos_id = c.sos_id AND r.party_id = c.party_id AND r.role = c.role
WHERE coalesce(c.party_kind, '') <> 'org' AND name_words(c.name_key) >= 2
  AND (r.valid_from IS NULL OR r.valid_from <= e.deed_on)
  AND (r.valid_to IS NULL OR r.valid_to >= e.deed_on)
GROUP BY gb.deed_uid, gb.sos_id, c.role;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.grantee_company_age_days' AS rule_id, 'instrument' AS subject_kind,
       gb.deed_uid AS subject_id, 'business' AS related_kind, gb.sos_id AS related_id,
       'grantee_company_age_days' AS fact, date_diff('day', f.formed_on, e.deed_on) AS value_num,
       [gb.deed_uid, gb.sos_id] AS citations
FROM df_grantee_biz gb JOIN df_deed e ON e.deed_uid = gb.deed_uid
JOIN (SELECT sos_id, min(formed_on) AS formed_on FROM df_biz WHERE formed_on IS NOT NULL
      GROUP BY sos_id) f ON f.sos_id = gb.sos_id;
"""

# Registry roles that run a company (not agents, organizers or process addresses, which
# thousands of companies share).
CONTROL_ROLES = ("member", "manager", "officer", "director")
# A company formed after a debt by the same people: per debt and registry entity formed after
# the debt's date, days from the debt to the formation. shared_officer: a person who runs the
# debtor's own registry entity (organization debtor, auto rule) also runs the new one under
# the same name key (two or more words) at the same address (or its building). debtor_officer:
# the person debtor runs the new one, linked by an auto rule (name and address).
SUCCESSOR_SQL = """
INSERT INTO df_rows BY NAME
WITH formed AS (
    SELECT sos_id, min(formed_on) AS formed_on FROM df_biz WHERE formed_on IS NOT NULL
    GROUP BY sos_id
), boss AS (
    SELECT DISTINCT sos_id, name_key, party_id, addr_key, base_key FROM company_people
    WHERE role IN ({roles}) AND coalesce(party_kind, '') <> 'org'
      AND name_words(name_key) >= 2
), own AS (
    SELECT DISTINCT d.instrument_uid AS debt_uid, dc.sos_id
    FROM debtors d JOIN debtor_companies dc ON dc.debtor_party_id = d.party_id
    WHERE dc.decision = 'auto' AND dc.rule_id LIKE 'org_name_registry%'
), shared AS MATERIALIZED (  -- one equality join per kind of address: an OR of the two compares
                             -- every pair of officers of one name
    SELECT b.sos_id, n.sos_id AS other
    FROM boss b JOIN boss n ON n.name_key = b.name_key AND n.addr_key = b.addr_key
    WHERE n.sos_id <> b.sos_id AND b.sos_id IN (SELECT sos_id FROM own)
    UNION
    SELECT b.sos_id, n.sos_id
    FROM boss b JOIN boss n ON n.name_key = b.name_key AND n.base_key = b.base_key
    WHERE n.sos_id <> b.sos_id AND b.sos_id IN (SELECT sos_id FROM own)
      AND (n.addr_key = n.base_key OR b.addr_key = b.base_key)
), hits AS (
    SELECT o.debt_uid, s.other AS sos_id, 'shared_officer' AS how, o.sos_id AS via
    FROM own o JOIN shared s ON s.sos_id = o.sos_id
    UNION ALL
    SELECT d.instrument_uid, n.sos_id, 'debtor_officer', d.party_id
    FROM debtors d JOIN debtor_companies dc ON dc.debtor_party_id = d.party_id
    JOIN boss n ON n.sos_id = dc.sos_id AND n.name_key = d.name_key
    WHERE dc.decision = 'auto' AND dc.rule_id = 'person_officer_address'
      AND coalesce(d.party_kind, '') <> 'org'
), dated AS MATERIALIZED (  -- before the dates are compared: every company by every debt is
                            -- 26 of Rhode Island's 40 seconds
    SELECT h.*, f.formed_on FROM hits h JOIN formed f ON f.sos_id = h.sos_id
)
SELECT 'derived_facts.company_formed_after_debt.' || h.how AS rule_id,
       x.debt_kind AS subject_kind, h.debt_uid AS subject_id, 'business' AS related_kind,
       h.sos_id AS related_id, 'company_formed_after_debt' AS fact,
       date_diff('day', x.debt_on, h.formed_on) AS value_num,
       [h.debt_uid, h.sos_id, min(h.via)] AS citations
FROM dated h JOIN df_debt x ON x.debt_uid = h.debt_uid
WHERE x.debt_on IS NOT NULL AND h.formed_on > x.debt_on
  AND h.sos_id NOT IN (SELECT sos_id FROM own WHERE own.debt_uid = h.debt_uid)
GROUP BY h.debt_uid, h.sos_id, h.how, x.debt_kind, x.debt_on, h.formed_on;
"""

# A debtor's own address (street line and ZIP) is the situs address of a parcel owned by one of
# the debtor's companies (entities.debtor_company_parcels, auto rule): the debtor may live or
# work in property held in the company's name.
# Per parcel linked to a person at confirmed level: whether a roll owner listed for it has the
# parcel's own situs address as mailing address (same street line and ZIP, resolve.addr).
OWNER_SITUS_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.owner_mailing_address_is_situs' AS rule_id, 'parcel' AS subject_kind,
       parcel_uid AS subject_id, 'owner_mailing_address_is_situs' AS fact,
       bool_or(mail_key = situs_key) AS value_bool,
       list_concat([parcel_uid], list(DISTINCT party_id ORDER BY party_id)) AS citations
FROM owners
WHERE coalesce(owner_basis, 'roll') = 'roll' AND situs_key IS NOT NULL AND mail_key IS NOT NULL
  AND parcel_uid IN (SELECT parcel_uid FROM df_person_lot)
GROUP BY parcel_uid;
"""

# Per parcel linked to a person at confirmed level: where the Census geocoder puts its situs
# address, kept only when the parcel has one situs address and the geocoder's county is the
# parcel's own (a street with no city or ZIP can match a same-named street elsewhere).
PLACE_SQL = """
CREATE OR REPLACE TEMP TABLE df_place AS
SELECT s.parcel_uid, min(g.address_id) AS address_id, any_value(g.tract_geoid) AS tract,
       any_value(g.lon) AS lon, any_value(g.lat) AS lat
FROM (SELECT DISTINCT parcel_uid, situs_address_id FROM df_situs
      WHERE superseded_at IS NULL AND situs_address_id IS NOT NULL
        AND parcel_uid IN (SELECT parcel_uid FROM df_person_lot)) s
JOIN (SELECT DISTINCT address_id, match, county_fips, tract_geoid, lon, lat FROM df_geo) g
  ON g.address_id = s.situs_address_id
WHERE g.match = 'Match' AND g.county_fips = split_part(s.parcel_uid, '-', 1)
  AND g.lon IS NOT NULL AND g.lat IS NOT NULL
  AND s.parcel_uid IN (SELECT parcel_uid FROM df_situs WHERE superseded_at IS NULL
                       AND situs_address_id IS NOT NULL
                       GROUP BY parcel_uid HAVING count(DISTINCT situs_address_id) = 1)
GROUP BY s.parcel_uid
HAVING count(*) = 1;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.parcel_census_tract' AS rule_id, 'parcel' AS subject_kind,
       parcel_uid AS subject_id, 'parcel_census_tract' AS fact, tract AS value_text,
       [parcel_uid, address_id] AS citations
FROM df_place WHERE tract IS NOT NULL;
"""

# Great-circle distance (mean Earth radius 6371.0088 km) from each placed parcel to the nearest
# current EIA-860 plant within 100 km; ties go to the lower facility_uid.
NEAREST_PLANT_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.nearest_power_plant_km' AS rule_id, 'parcel' AS subject_kind,
       parcel_uid AS subject_id, 'facility' AS related_kind, facility_uid AS related_id,
       'nearest_power_plant_km' AS fact, round(km, 3) AS value_num,
       [parcel_uid, address_id, facility_uid] AS citations
FROM (
    SELECT p.parcel_uid, p.address_id, f.facility_uid,
           2 * 6371.0088 * asin(sqrt(
               pow(sin(radians(f.latitude - p.lat) / 2), 2)
               + cos(radians(p.lat)) * cos(radians(f.latitude))
                 * pow(sin(radians(f.longitude - p.lon) / 2), 2))) AS km
    FROM df_place p
    JOIN (SELECT DISTINCT facility_uid, latitude, longitude FROM df_fac
          WHERE superseded_at IS NULL AND facility_kind = 'power_plant'
            AND latitude IS NOT NULL AND longitude IS NOT NULL) f
      ON abs(f.latitude - p.lat) <= 1
     AND abs(f.longitude - p.lon) <= 1 / greatest(cos(radians(p.lat)), 0.1)
)
WHERE km <= 100
QUALIFY row_number() OVER (PARTITION BY parcel_uid ORDER BY km, facility_uid) = 1;
"""

# Per placed parcel: is its tract on Treasury's 2027 Opportunity Zone list? Run only when the
# lake holds the list, so an absent list never reads as "no".
QOZ_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.parcel_tract_in_qoz_2027' AS rule_id, 'parcel' AS subject_kind,
       p.parcel_uid AS subject_id, 'parcel_tract_in_qoz_2027' AS fact,
       q.geoid IS NOT NULL AS value_bool,
       CASE WHEN q.geoid IS NULL THEN [p.parcel_uid, p.address_id]
            ELSE [p.parcel_uid, p.address_id, q.source_record_id] END AS citations
FROM df_place p
LEFT JOIN (SELECT geoid, min(source_record_id) AS source_record_id FROM df_qoz
           WHERE superseded_at IS NULL AND vintage = 'qoz_2027' AND geo_type = 'tract'
             AND measure = 'qoz_designated' AND value = 1
           GROUP BY geoid) q ON q.geoid = p.tract
WHERE p.tract IS NOT NULL;
"""

COMPANY_SITUS_SQL = """
INSERT INTO df_rows BY NAME
WITH here AS MATERIALIZED (  -- the parcels at each debtor's address first, not every company parcel
    SELECT DISTINCT d.party_id, o.parcel_uid
    FROM debtors d JOIN owners o ON o.situs_key = d.addr_key
    WHERE NOT starts_with(d.party_id, 'owner-of:')
      AND d.party_id IN (SELECT debtor_party_id FROM debtor_companies WHERE decision = 'auto')
)
SELECT 'derived_facts.debtor_address_at_company_parcel' AS rule_id,
       'party' AS subject_kind, here.party_id AS subject_id, 'parcel' AS related_kind,
       cp.parcel_uid AS related_id, 'debtor_address_at_company_parcel' AS fact,
       true AS value_bool, [here.party_id, min(cp.sos_id), cp.parcel_uid] AS citations
FROM here JOIN debtor_company_parcels cp ON cp.debtor_party_id = here.party_id
                                        AND cp.parcel_uid = here.parcel_uid
WHERE cp.decision = 'auto'
GROUP BY here.party_id, cp.parcel_uid;
"""

# Resale by the grantee: per deed a debtor granted (df_scope), the first later deed of the same
# parcel in which one of its grantees (same organization name, or person name key of two or
# more words) is a grantor; days from the first deed to it.
RESALE_SQL = """
INSERT INTO df_rows BY NAME
WITH first AS (
    SELECT DISTINCT s.deed_uid, g.parcel_uid, g.who, e.deed_on
    FROM df_scope s JOIN df_deed_name g ON g.deed_uid = s.deed_uid AND g.role = 'grantee'
    JOIN df_deed e ON e.deed_uid = s.deed_uid
    WHERE e.deed_on IS NOT NULL
), later AS (
    SELECT f.deed_uid, n.deed_uid AS resale_uid, date_diff('day', f.deed_on, e.deed_on) AS days
    FROM first f JOIN df_deed_name n ON n.parcel_uid = f.parcel_uid AND n.who = f.who
                                     AND n.role = 'grantor' AND n.deed_uid <> f.deed_uid
    JOIN df_deed e ON e.deed_uid = n.deed_uid
    WHERE e.deed_on >= f.deed_on
    QUALIFY row_number() OVER (PARTITION BY f.deed_uid ORDER BY e.deed_on, n.deed_uid) = 1
)
SELECT 'derived_facts.grantee_resold_days_after' AS rule_id, 'instrument' AS subject_kind,
       deed_uid AS subject_id, 'instrument' AS related_kind, resale_uid AS related_id,
       'grantee_resold_days_after' AS fact, days AS value_num,
       [deed_uid, resale_uid] AS citations
FROM later;
"""

# People a registry lists as running a debtor's company (auto rule): distinct person name keys
# of two or more words in a member, manager, officer or director role. No row when it lists
# none (some registries list only agents).
CONTROL_COUNT_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.company_control_people' AS rule_id, 'business' AS subject_kind,
       c.sos_id AS subject_id, 'company_control_people' AS fact,
       count(DISTINCT c.name_key) AS value_num, [c.sos_id] AS citations
FROM company_people c
WHERE c.sos_id IN (SELECT sos_id FROM debtor_companies WHERE decision = 'auto')
  AND c.role IN ({roles}) AND coalesce(c.party_kind, '') <> 'org'
  AND name_words(c.name_key) >= 2
GROUP BY c.sos_id;
"""

# Obligor class of a debtor that is not a person, from words in its name
# (config/derived_facts.yaml obligor_class): the first class that matches. The patterns are
# written into the SQL, so each is compiled once; read from a table it is compiled per row.
OBLIGOR_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.obligor_class' AS rule_id, 'party' AS subject_kind,
       d.party_id AS subject_id, 'obligor_class' AS fact,
       arg_min(d.cls, d.ord) AS value_text, [d.party_id] AS citations
FROM (SELECT party_id, CASE {classes} END AS cls, CASE {orders} END AS ord
      FROM (SELECT DISTINCT party_id, upper(raw_name) AS name FROM debtors
            WHERE coalesce(party_kind, '') <> 'person' AND coalesce(raw_name, '') <> ''
              AND NOT starts_with(party_id, 'owner-of:'))) d
WHERE d.cls IS NOT NULL
GROUP BY d.party_id;
"""

LIEN_PARCEL_SQL = """
-- Per debt and parcel: the first deed out of the debtor recorded on or after the debt.
CREATE OR REPLACE TEMP TABLE df_deed_out AS
SELECT k.debt_uid, d.debt_kind, d.debt_on, d.source_id, d.released, k.parcel_uid, k.deed_uid,
       e.deed_on, k.link
FROM df_link k JOIN df_debt d USING (debt_uid) JOIN df_deed e USING (deed_uid)
WHERE k.role = 'grantor' AND e.deed_on >= d.debt_on
QUALIFY row_number() OVER (PARTITION BY k.debt_uid, k.parcel_uid
                           ORDER BY e.deed_on, k.deed_uid) = 1;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.deed_out_days_after_lien.' || link AS rule_id,
       debt_kind AS subject_kind, debt_uid AS subject_id, 'parcel' AS related_kind,
       parcel_uid AS related_id, 'deed_out_days_after_lien' AS fact,
       date_diff('day', debt_on, deed_on) AS value_num, [debt_uid, deed_uid] AS citations
FROM df_deed_out;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.release_after_deed_out.' || o.link AS rule_id,
       o.debt_kind AS subject_kind, o.debt_uid AS subject_id, 'parcel' AS related_kind,
       o.parcel_uid AS related_id, 'release_after_deed_out' AS fact,
       CASE WHEN NOT o.released THEN false ELSE r.last_on > o.deed_on END AS value_bool,
       [o.debt_uid, o.deed_uid] AS citations
FROM df_deed_out o LEFT JOIN (SELECT debt_uid, max(released_on) AS last_on FROM df_release
                              GROUP BY debt_uid) r USING (debt_uid)
WHERE o.source_id IN (SELECT source_id FROM df_debt WHERE released)
  AND (NOT o.released OR r.last_on IS NOT NULL);
-- Ownership periods: from a deed into the debtor to the first later deed out of the debtor.
CREATE OR REPLACE TEMP TABLE df_period AS
SELECT i.debt_uid, i.parcel_uid, i.deed_uid AS in_uid, i.link, e.deed_on AS start_on,
       (SELECT min(e2.deed_on) FROM df_link o JOIN df_deed e2 ON e2.deed_uid = o.deed_uid
        WHERE o.debt_uid = i.debt_uid AND o.parcel_uid = i.parcel_uid AND o.role = 'grantor'
          AND e2.deed_on > e.deed_on) AS end_on
FROM df_link i JOIN df_deed e ON e.deed_uid = i.deed_uid WHERE i.role = 'grantee';
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.lien_recorded_during_debtor_ownership.' || min(p.link) AS rule_id,
       d.debt_kind AS subject_kind, p.debt_uid AS subject_id, 'parcel' AS related_kind,
       p.parcel_uid AS related_id, 'lien_recorded_during_debtor_ownership' AS fact,
       bool_or(p.start_on <= d.debt_on AND (p.end_on IS NULL OR d.debt_on < p.end_on))
           AS value_bool,
       list_concat([p.debt_uid], list(DISTINCT p.in_uid ORDER BY p.in_uid)) AS citations
FROM df_period p JOIN df_debt d USING (debt_uid)
WHERE d.debt_on IS NOT NULL
GROUP BY d.debt_kind, p.debt_uid, p.parcel_uid;
"""

NEW_MORTGAGE_SQL = """
INSERT INTO df_rows BY NAME
WITH mort AS (
    SELECT DISTINCT l.parcel_uid, i.instrument_uid, i.recorded_on
    FROM m_lot l JOIN m_inst i ON i.instrument_uid = l.instrument_uid
    WHERE i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST') AND i.recorded_on IS NOT NULL
      AND l.parcel_uid IN (SELECT parcel_uid FROM df_deed_out)
), first AS (
    SELECT o.debt_uid, o.debt_kind, o.parcel_uid, o.deed_uid, o.link,
           m.instrument_uid AS mortgage_uid
    FROM df_deed_out o JOIN mort m ON m.parcel_uid = o.parcel_uid AND m.recorded_on > o.deed_on
    QUALIFY row_number() OVER (PARTITION BY o.debt_uid, o.parcel_uid
                               ORDER BY m.recorded_on, m.instrument_uid) = 1
), lender AS (
    SELECT ip.instrument_uid, string_agg(DISTINCT p.raw_name, '; ' ORDER BY p.raw_name)
               AS lenders
    FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
    WHERE ip.role = 'lender' AND ip.instrument_uid IN (SELECT mortgage_uid FROM first)
      AND coalesce(p.raw_name, '') <> ''
    GROUP BY ip.instrument_uid
)
SELECT 'derived_facts.new_mortgage_after_deed_out.' || f.link AS rule_id,
       f.debt_kind AS subject_kind, f.debt_uid AS subject_id, 'parcel' AS related_kind,
       f.parcel_uid AS related_id, 'new_mortgage_after_deed_out' AS fact,
       l.lenders AS value_text, [f.debt_uid, f.deed_uid, f.mortgage_uid] AS citations
FROM first f JOIN lender l ON l.instrument_uid = f.mortgage_uid;
"""

# A mortgage recorded the same day as a deed on its lot into one of its borrowers: the
# printed pattern of a purchase-money loan. Names compare like every deed fact (df_who).
SAME_DAY_DEED_SQL = """
INSERT INTO df_rows BY NAME
WITH mort AS (
    SELECT DISTINCT l.lien_uid, l.parcel_uid, i.recorded_on
    FROM lien_status l
    JOIN (SELECT instrument_uid, min(recorded_on) AS recorded_on FROM m_inst GROUP BY 1) i
      ON i.instrument_uid = l.lien_uid
    WHERE l.legal_form = 'recorded_mortgage' AND i.recorded_on IS NOT NULL
), borrower AS (
    SELECT DISTINCT ip.instrument_uid,
           df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm) AS who
    FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
    WHERE ip.role = 'borrower' AND ip.instrument_uid IN (SELECT lien_uid FROM mort)
), bought AS MATERIALIZED (  -- a day's deeds in the city are only paired on their own parcels
    SELECT n.deed_uid, n.parcel_uid, n.who, d.deed_on
    FROM df_deed_name n JOIN df_deed d ON d.deed_uid = n.deed_uid WHERE n.role = 'grantee'
)
SELECT 'derived_facts.mortgage_same_day_as_deed_to_borrower' AS rule_id,
       'instrument' AS subject_kind, m.lien_uid AS subject_id, 'instrument' AS related_kind,
       n.deed_uid AS related_id, 'mortgage_same_day_as_deed_to_borrower' AS fact,
       true AS value_bool, [m.lien_uid, n.deed_uid, m.parcel_uid] AS citations
FROM mort m JOIN bought n ON n.parcel_uid = m.parcel_uid AND n.deed_on = m.recorded_on
JOIN borrower b ON b.instrument_uid = m.lien_uid AND b.who = n.who
QUALIFY row_number() OVER (PARTITION BY m.lien_uid, n.deed_uid ORDER BY m.parcel_uid) = 1;
"""

LIEN_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.lien_age_days' AS rule_id, debt_kind AS subject_kind,
       debt_uid AS subject_id, 'lien_age_days' AS fact,
       date_diff('day', debt_on, {as_of}) AS value_num, [debt_uid] AS citations
FROM df_debt WHERE debt_on IS NOT NULL;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.instrument_unmatched' AS rule_id, 'instrument' AS subject_kind,
       debt_uid AS subject_id, 'instrument_unmatched' AS fact,
       NOT (debt_uid IN (SELECT instrument_uid FROM d_lot)
            OR debt_uid IN (SELECT instrument_uid FROM matches)) AS value_bool,
       [debt_uid] AS citations
FROM df_debt WHERE debt_kind = 'instrument';
"""

LIS_PENDENS_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.lis_pendens_age_days' AS rule_id, 'instrument' AS subject_kind,
       instrument_uid AS subject_id, 'lis_pendens_age_days' AS fact,
       date_diff('day', min(recorded_on), {as_of}) AS value_num, [instrument_uid] AS citations
FROM debtors
WHERE doc_type = 'LIS_PENDENS' AND recorded_on IS NOT NULL
GROUP BY instrument_uid;
"""

LOTS_UNMATCHED_SQL = """
UPDATE df_rows SET value_bool = false
WHERE fact = 'instrument_unmatched' AND value_bool
  AND subject_id IN (SELECT instrument_uid FROM lots);
"""

MORTGAGE_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.lien_age_days' AS rule_id, 'instrument' AS subject_kind,
       instrument_uid AS subject_id, 'lien_age_days' AS fact,
       date_diff('day', min(recorded_on), {as_of}) AS value_num,
       [instrument_uid] AS citations
FROM mortgage_status
WHERE recorded_on IS NOT NULL AND instrument_uid NOT IN (SELECT debt_uid FROM df_debt)
  AND instrument_uid IN (SELECT lien_uid FROM lien_status WHERE legal_form = 'recorded_mortgage')
GROUP BY instrument_uid;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.days_past_maturity' AS rule_id, 'instrument' AS subject_kind,
       m.instrument_uid AS subject_id, 'days_past_maturity' AS fact,
       date_diff('day', min(m.maturity_date), {as_of}) AS value_num,
       [m.instrument_uid] AS citations
FROM df_maturity m
WHERE m.maturity_date IS NOT NULL
  AND m.instrument_uid IN (SELECT lien_uid FROM lien_status WHERE legal_form = 'recorded_mortgage')
GROUP BY m.instrument_uid;
"""

# Documents recorded against a lien_status mortgage that do not close it: one row per citing
# instrument and ref type (a partial release frees one lot and leaves the mortgage open).
LATER_REF_TYPES = ("partial_release", "assigns", "modifies", "extends", "subordinates",
                   "corrects", "re_records", "substitutes_trustee")  # fmt: skip
LATER_INSTRUMENT_SQL = """
INSERT INTO df_rows BY NAME
SELECT DISTINCT 'derived_facts.mortgage_later_instrument' AS rule_id,
       'instrument' AS subject_kind, r.to_uid AS subject_id, 'instrument' AS related_kind,
       r.from_uid AS related_id, 'mortgage_later_instrument' AS fact, r.ref_type AS value_text,
       [r.to_uid, r.from_uid] AS citations
FROM m_ref r
WHERE r.ref_type IN ({ref_types}) AND r.from_uid IS NOT NULL
  AND r.to_uid IN (SELECT lien_uid FROM lien_status WHERE legal_form = 'recorded_mortgage');
"""

# Recorded releases that close nothing the run knows: no lien_status row (mortgage or judgment)
# and no debt (df_release) names them as the matched release. What each cites, if anything,
# says whether the lien it releases is outside the loaded records.
RELEASE_UNMATCHED_SQL = """
CREATE OR REPLACE TEMP TABLE df_rel AS
SELECT DISTINCT instrument_uid AS release_uid FROM ({insts})
WHERE doc_type = 'RELEASE' AND instrument_uid IS NOT NULL;
CREATE OR REPLACE TEMP TABLE df_rel_cites AS
SELECT DISTINCT from_uid AS release_uid, to_uid FROM ({refs})
WHERE ref_type = 'releases' AND to_uid IS NOT NULL
  AND from_uid IN (SELECT release_uid FROM df_rel);
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.release_matches_no_lien.'
       || CASE WHEN c.to_uid IS NULL THEN 'cites_none'
               WHEN c.to_uid IN (SELECT instrument_uid FROM ({insts})) THEN 'cites_loaded'
               ELSE 'cites_unloaded' END AS rule_id,
       'instrument' AS subject_kind, r.release_uid AS subject_id,
       CASE WHEN c.to_uid IS NOT NULL THEN 'instrument' END AS related_kind,
       c.to_uid AS related_id, 'release_matches_no_lien' AS fact, true AS value_bool,
       CASE WHEN c.to_uid IS NULL THEN [r.release_uid]
            ELSE [r.release_uid, c.to_uid] END AS citations
FROM df_rel r LEFT JOIN df_rel_cites c USING (release_uid)
WHERE r.release_uid NOT IN (SELECT release_uid FROM df_release WHERE release_uid IS NOT NULL)
  AND r.release_uid NOT IN ({matched});
"""

# A lis pendens on a parcel and the earlier lien or mortgage on the same parcel whose holder
# is named on it (not as the owner it was matched through): the dated tie between a
# foreclosure filing and the instrument it may foreclose. The rule_id names the earlier
# instrument's doc_type; nothing says which one the suit enforces.
LIS_PENDENS_HOLDER_SQL = """
CREATE OR REPLACE TEMP TABLE df_lp AS
SELECT DISTINCT d.instrument_uid AS lp_uid, m.parcel_uid, d.recorded_on AS lp_on
FROM debtors d
JOIN matches m ON m.instrument_uid = d.instrument_uid AND m.debtor_party_id = d.party_id
WHERE d.doc_type = 'LIS_PENDENS' AND m.decision = 'auto' AND m.parcel_uid IS NOT NULL
  AND d.recorded_on IS NOT NULL;
CREATE OR REPLACE TEMP TABLE df_lp_name AS
WITH ip AS MATERIALIZED (
    SELECT DISTINCT instrument_uid, party_id FROM d_ip ip
    WHERE instrument_uid IN (SELECT lp_uid FROM df_lp)
      AND NOT EXISTS (SELECT 1 FROM debtors d WHERE d.instrument_uid = ip.instrument_uid
                                                AND d.party_id = ip.party_id)
), p AS MATERIALIZED (
    SELECT * FROM d_party WHERE party_id IN (SELECT party_id FROM ip)
)
SELECT DISTINCT ip.instrument_uid AS lp_uid,
       df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm) AS who
FROM ip JOIN p ON p.party_id = ip.party_id
WHERE df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm) IS NOT NULL;
CREATE OR REPLACE TEMP TABLE df_prior (prior_uid VARCHAR, prior_kind VARCHAR,
                                       doc_type VARCHAR, parcel_uid VARCHAR, prior_on DATE,
                                       who VARCHAR);
INSERT INTO df_prior
SELECT DISTINCT c.claim_uid, c.claim_kind, lower(d.doc_type), m.parcel_uid, c.claim_on,
       df_who(CASE WHEN cc.org IS NOT NULL THEN 'org' END, name_key(cc.raw_name), cc.org)
FROM claims c JOIN claim_creditor cc ON cc.claim_uid = c.claim_uid
JOIN matches m ON m.instrument_uid = c.claim_uid AND m.decision = 'auto'
JOIN (SELECT instrument_uid, min(doc_type) AS doc_type FROM debtors GROUP BY 1) d
  ON d.instrument_uid = c.claim_uid
WHERE m.parcel_uid IN (SELECT parcel_uid FROM df_lp) AND c.claim_on IS NOT NULL
  AND d.doc_type <> 'LIS_PENDENS';
{mortgages}
INSERT INTO df_rows BY NAME
SELECT DISTINCT 'derived_facts.lis_pendens_names_prior_holder.' || h.doc_type AS rule_id,
       'instrument' AS subject_kind, l.lp_uid AS subject_id, h.prior_kind AS related_kind,
       h.prior_uid AS related_id, 'lis_pendens_names_prior_holder' AS fact,
       date_diff('day', h.prior_on, l.lp_on) AS value_num,
       [l.lp_uid, h.prior_uid, l.parcel_uid] AS citations
FROM df_lp l JOIN df_prior h ON h.parcel_uid = l.parcel_uid AND h.prior_on <= l.lp_on
JOIN df_lp_name n ON n.lp_uid = l.lp_uid AND n.who = h.who
QUALIFY row_number() OVER (PARTITION BY l.lp_uid, h.prior_uid ORDER BY l.parcel_uid) = 1;
"""
# A mortgage's holders on its lot: its lender and the assignees of assignments citing it.
LP_MORTGAGE_SQL = """
INSERT INTO df_prior
SELECT DISTINCT l.lien_uid, 'instrument', 'mortgage', l.parcel_uid, i.recorded_on,
       df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm)
FROM lien_status l
JOIN (SELECT instrument_uid, min(recorded_on) AS recorded_on FROM m_inst GROUP BY 1) i
  ON i.instrument_uid = l.lien_uid
JOIN (SELECT instrument_uid AS lien_uid, party_id FROM m_ip WHERE role = 'lender'
      UNION SELECT r.to_uid, ip.party_id FROM m_ref r
      JOIN m_ip ip ON ip.instrument_uid = r.from_uid AND ip.role = 'assignee'
      WHERE r.ref_type = 'assigns') h ON h.lien_uid = l.lien_uid
JOIN m_party p ON p.party_id = h.party_id
WHERE l.legal_form = 'recorded_mortgage' AND l.parcel_uid IN (SELECT parcel_uid FROM df_lp)
  AND i.recorded_on IS NOT NULL
  AND df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm) IS NOT NULL;
"""

# A lien_status mortgage's assignment chain: the assignments that cite it (instrument_ref
# assigns), the names on them, MERS anywhere on it, an assignment that names no assignee, and
# a matched release whose releasing (lender) name is none of the chain's names.
CHAIN_SQL = """
CREATE OR REPLACE TEMP TABLE df_chain_doc AS
SELECT DISTINCT r.to_uid AS mortgage_uid, r.from_uid AS doc_uid
FROM m_ref r
WHERE r.ref_type = 'assigns' AND r.from_uid IS NOT NULL
  AND r.to_uid IN (SELECT lien_uid FROM lien_status WHERE legal_form = 'recorded_mortgage');
CREATE OR REPLACE TEMP TABLE df_chain_name AS
SELECT DISTINCT d.mortgage_uid, d.doc_uid, ip.role, p.raw_name, name_key(p.raw_name) AS k
FROM (SELECT mortgage_uid, doc_uid FROM df_chain_doc
      UNION SELECT DISTINCT lien_uid, lien_uid FROM lien_status
            WHERE legal_form = 'recorded_mortgage') d
JOIN m_ip ip ON ip.instrument_uid = d.doc_uid JOIN m_party p ON p.party_id = ip.party_id
WHERE ip.role IN ('lender', 'assignor', 'assignee');
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.mers_named' AS rule_id, 'instrument' AS subject_kind,
       mortgage_uid AS subject_id, 'mers_named' AS fact,
       string_agg(DISTINCT role, '; ' ORDER BY role) AS value_text,
       list_concat([mortgage_uid], coalesce(list(DISTINCT doc_uid ORDER BY doc_uid)
           FILTER (WHERE doc_uid <> mortgage_uid), [])) AS citations
FROM df_chain_name
WHERE regexp_matches(upper(raw_name), 'MORTGAGE ELECTRONIC REGISTRATION|(^|[^A-Z])MERS([^A-Z]|$)')
GROUP BY mortgage_uid;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.assignment_names_assignee' AS rule_id, 'instrument' AS subject_kind,
       c.mortgage_uid AS subject_id, 'instrument' AS related_kind, c.doc_uid AS related_id,
       'assignment_names_assignee' AS fact,
       EXISTS (SELECT 1 FROM m_ip ip WHERE ip.instrument_uid = c.doc_uid
                                       AND ip.role = 'assignee') AS value_bool,
       [c.mortgage_uid, c.doc_uid] AS citations
FROM df_chain_doc c
WHERE c.doc_uid IN (SELECT instrument_uid FROM m_ip);
INSERT INTO df_rows BY NAME
WITH chained AS (
    SELECT DISTINCT l.lien_uid, l.release_uid
    FROM lien_status l
    JOIN (SELECT instrument_uid, list(DISTINCT k) AS ks FROM m_names
          WHERE role = 'lender' AND k IS NOT NULL GROUP BY instrument_uid) s
      ON s.instrument_uid = l.release_uid
    JOIN (SELECT mortgage_uid, list(DISTINCT k) AS ks FROM df_chain_name
          WHERE role IN ('lender', 'assignee') AND k IS NOT NULL GROUP BY mortgage_uid) c
      ON c.mortgage_uid = l.lien_uid
    WHERE list_has_any(s.ks, c.ks)
)
SELECT DISTINCT 'derived_facts.release_party_in_assignment_chain' AS rule_id,
       'instrument' AS subject_kind, l.lien_uid AS subject_id, 'instrument' AS related_kind,
       l.release_uid AS related_id, 'release_party_in_assignment_chain' AS fact,
       EXISTS (SELECT 1 FROM chained c WHERE c.lien_uid = l.lien_uid
                                         AND c.release_uid = l.release_uid) AS value_bool,
       [l.lien_uid, l.release_uid] AS citations
FROM lien_status l
WHERE l.legal_form = 'recorded_mortgage' AND l.status = 'release_matched'
  AND l.release_uid IS NOT NULL
  AND l.lien_uid IN (SELECT mortgage_uid FROM df_chain_doc)
  AND EXISTS (SELECT 1 FROM m_names s WHERE s.instrument_uid = l.release_uid
                                        AND s.role = 'lender');
"""

# Per released lien_status mortgage: the later MORTGAGE or DEED_OF_TRUST on one of its lots
# whose lender has the same key (organization name, or person name key of two or more words)
# as one of its lenders, the one recorded nearest the release; days from release to it.
SAME_LENDER_SQL = """
INSERT INTO df_rows BY NAME
WITH day AS (
    SELECT instrument_uid, min(recorded_on) AS recorded_on FROM m_inst GROUP BY 1
), rel AS (
    SELECT DISTINCT l.lien_uid, l.parcel_uid, l.release_uid, r.recorded_on AS release_on,
           m.recorded_on AS mortgage_on
    FROM lien_status l JOIN day r ON r.instrument_uid = l.release_uid
    JOIN day m ON m.instrument_uid = l.lien_uid
    WHERE l.status = 'release_matched' AND r.recorded_on IS NOT NULL
      AND m.recorded_on IS NOT NULL AND l.legal_form = 'recorded_mortgage'
), lk AS (  -- each instrument's lender keys, as one list: joined on the key itself, a big
           -- bank's mortgages would pair with each other
    SELECT instrument_uid, list(DISTINCT k) AS ks FROM (
        SELECT ip.instrument_uid,
               coalesce(nullif(p.org_name_norm, ''),
                        CASE WHEN name_words(name_key(p.raw_name)) >= 2
                             THEN name_key(p.raw_name) END) AS k
        FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
        WHERE ip.role = 'lender')
    WHERE k IS NOT NULL GROUP BY instrument_uid
), later AS (
    SELECT DISTINCT l.parcel_uid, i.instrument_uid, i.recorded_on
    FROM m_lot l JOIN m_inst i ON i.instrument_uid = l.instrument_uid
    WHERE i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST') AND i.recorded_on IS NOT NULL
), hit AS (
    SELECT rel.lien_uid, rel.release_uid, n.instrument_uid AS new_uid,
           date_diff('day', rel.release_on, n.recorded_on) AS days
    FROM rel JOIN later n ON n.parcel_uid = rel.parcel_uid AND n.instrument_uid <> rel.lien_uid
                         AND n.recorded_on > rel.mortgage_on
    JOIN lk a ON a.instrument_uid = rel.lien_uid
    JOIN lk b ON b.instrument_uid = n.instrument_uid
    WHERE list_has_any(a.ks, b.ks)
    QUALIFY row_number() OVER (PARTITION BY rel.lien_uid
                               ORDER BY abs(days), days, n.instrument_uid) = 1
)
SELECT 'derived_facts.same_lender_mortgage_days_from_release' AS rule_id,
       'instrument' AS subject_kind, lien_uid AS subject_id, 'instrument' AS related_kind,
       new_uid AS related_id, 'same_lender_mortgage_days_from_release' AS fact,
       days AS value_num, [lien_uid, release_uid, new_uid] AS citations
FROM hit;
"""

# Each side is keyed by parcel and by what must agree (name, address or company), so only hits
# are ever paired (joined on the name or address first, New York filled the disk).
INSIDER_LENDER_SQL = """
INSERT INTO df_rows BY NAME
WITH ms AS MATERIALIZED (
    SELECT DISTINCT instrument_uid AS mortgage_uid, parcel_uid FROM mortgage_status
    WHERE parcel_uid IN (SELECT parcel_uid FROM df_auto)
), printed AS MATERIALIZED (
    SELECT DISTINCT ip.instrument_uid, p.party_id, p.raw_name, p.org_name_norm, a.line1, a.zip5
    FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
    LEFT JOIN df_m_addr a ON a.address_id = p.address_id
    WHERE ip.role = 'lender' AND ip.instrument_uid IN (SELECT mortgage_uid FROM ms)
), nk AS MATERIALIZED (  -- a bank's name and address once, not once per mortgage
    SELECT raw_name, name_key(raw_name) AS k FROM (SELECT DISTINCT raw_name FROM printed)
), st AS MATERIALIZED (
    SELECT line1, nullif(street_norm(line1), '') AS street
    FROM (SELECT DISTINCT line1 FROM printed WHERE line1 IS NOT NULL)
), lend AS MATERIALIZED (
    SELECT DISTINCT p.instrument_uid, p.party_id,
           nullif(coalesce(p.org_name_norm, ''), '') AS org, nk.k,
           st.street || '|' || p.zip5 AS addr_key
    FROM printed p LEFT JOIN nk ON nk.raw_name = p.raw_name LEFT JOIN st ON st.line1 = p.line1
), deb_key AS MATERIALIZED (
    -- The lender is the debtor under the same name (organization name, or a person's name
    -- key of two or more words).
    SELECT party_id, 'debtor_name' AS how, 'org|' || org_name_norm AS key FROM debtors
    WHERE party_kind = 'org' AND coalesce(org_name_norm, '') <> ''
    UNION
    SELECT party_id, 'debtor_name', 'person|' || name_key FROM debtors
    WHERE coalesce(party_kind, '') <> 'org' AND name_words(name_key) >= 2
    UNION
    -- The lender's address of record is the debtor's (street and ZIP).
    SELECT party_id, 'debtor_address', addr_key FROM debtors WHERE addr_key IS NOT NULL
    {company_debtor}
), lend_key AS MATERIALIZED (
    SELECT * FROM (
        SELECT instrument_uid, party_id, 'debtor_name' AS how,
               CASE WHEN org IS NULL THEN 'person|' || k ELSE 'org|' || org END AS key
        FROM lend
        UNION ALL
        SELECT instrument_uid, party_id, 'debtor_address', addr_key FROM lend
        {company_lender}
    ) WHERE (how, key) IN (SELECT (how, key) FROM deb_key)
), lender_side AS MATERIALIZED (
    SELECT ms.mortgage_uid, ms.parcel_uid, l.party_id, l.how, l.key
    FROM ms JOIN lend_key l ON l.instrument_uid = ms.mortgage_uid
), debtor_side AS MATERIALIZED (
    SELECT a.party_id, a.parcel_uid, d.how, d.key
    FROM df_auto a JOIN (SELECT * FROM deb_key
                         WHERE (how, key) IN (SELECT (how, key) FROM lend_key)) d
      ON d.party_id = a.party_id
)
SELECT 'derived_facts.lender_related_to_debtor' AS rule_id, 'instrument' AS subject_kind,
       l.mortgage_uid AS subject_id, 'party' AS related_kind, d.party_id AS related_id,
       'lender_related_to_debtor' AS fact, string_agg(DISTINCT l.how, '; ' ORDER BY l.how)
           AS value_text,
       [l.mortgage_uid, d.party_id, min(l.party_id)] AS citations
FROM lender_side l
JOIN debtor_side d ON d.parcel_uid = l.parcel_uid AND d.key = l.key AND d.how = l.how
GROUP BY l.mortgage_uid, d.party_id;
"""

# A lender of a mortgage on a debtor's matched parcel that names exactly one registry entity
# (organization name key, every name the entity has carried): that entity's status as the
# registry prints it (active, inactive, dissolved, revoked, ...).
LENDER_REGISTRY_SQL = """
INSERT INTO df_rows BY NAME
WITH mp AS (
    SELECT DISTINCT s.instrument_uid AS mortgage_uid
    FROM mortgage_status s JOIN df_auto a ON a.parcel_uid = s.parcel_uid
), lend AS (
    SELECT DISTINCT ip.instrument_uid, p.party_id, p.org_name_norm AS org
    FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
    WHERE ip.role = 'lender' AND ip.instrument_uid IN (SELECT mortgage_uid FROM mp)
      AND coalesce(p.org_name_norm, '') <> ''
)
SELECT 'derived_facts.lender_registry_status' AS rule_id, 'instrument' AS subject_kind,
       l.instrument_uid AS subject_id, 'business' AS related_kind, b.sos_id AS related_id,
       'lender_registry_status' AS fact, lower(b.status) AS value_text,
       [l.instrument_uid, min(l.party_id), b.sos_id] AS citations
FROM lend l JOIN biz_key_id k ON k.org_key = l.org AND NOT k.ambiguous
JOIN biz b ON b.sos_id = k.sos_id
WHERE coalesce(b.status, '') <> ''
GROUP BY l.instrument_uid, b.sos_id, b.status;
"""

# A claim whose creditor of record (resolve.CREDITOR_SQL) names exactly one registry entity
# (organization name key): that entity's status as the registry prints it. Assignees are not
# loaded, so the holder here is the creditor the record names.
HOLDER_REGISTRY_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.holder_registry_status' AS rule_id,
       CASE c.claim_kind WHEN 'judgment' THEN 'judgment' ELSE 'instrument' END AS subject_kind,
       c.claim_uid AS subject_id, 'business' AS related_kind, b.sos_id AS related_id,
       'holder_registry_status' AS fact, lower(b.status) AS value_text,
       [c.claim_uid, min(cc.party_id), b.sos_id] AS citations
FROM claims c JOIN claim_creditor cc ON cc.claim_uid = c.claim_uid
JOIN biz_key_id k ON k.org_key = cc.org AND NOT k.ambiguous
JOIN biz b ON b.sos_id = k.sos_id
WHERE cc.org IS NOT NULL AND coalesce(b.status, '') <> ''
GROUP BY c.claim_uid, c.claim_kind, b.sos_id, b.status;
"""

# A record that names a debtor as the one owed (a receivable the debtor may hold): a party
# with the debtor's name is the creditor of record on a claim in the run (a recorded lien, or
# a court judgment's creditor or plaintiff, resolve.CREDITOR_SQL), the secured party on a UCC
# financing statement, or the lender on a mortgage (mortgage sources). Same rule as
# lender_related_to_debtor: an organization by its normalized name, a person by a name key of
# two or more words. Name only, so every row is a lead; a record where the same party is also
# a debtor is left out.
# value_text is the role (the amount is on the cited record).
# A name with more debtor-and-record pairs than this (a national bank printed as a debtor on
# 1,400 documents and as the lender on 196,000) is not listed pair by pair: each of its debtors
# has one row with the count of the records. New York would have had 740 million rows.
CREDITOR_PAIRS_MAX = 100_000
DEBTOR_AS_CREDITOR_SQL = """
INSERT INTO df_rows BY NAME
WITH deb AS MATERIALIZED (
    SELECT DISTINCT party_id, 'org|' || org_name_norm AS key FROM debtors
    WHERE party_kind = 'org' AND coalesce(org_name_norm, '') <> ''
    UNION
    SELECT party_id, 'person|' || name_key FROM debtors
    WHERE coalesce(party_kind, '') <> 'org' AND name_words(name_key) >= 2
), cred AS MATERIALIZED (
    SELECT * FROM (
        SELECT uid, party_id, role,
               CASE WHEN org IS NULL THEN 'person|' || k ELSE 'org|' || org END AS key
        FROM (
            SELECT cc.claim_uid AS uid, cc.party_id, cc.org, name_key(cc.raw_name) AS k,
                   'creditor_of_record' AS role
            FROM claim_creditor cc
            UNION ALL
            SELECT ip.instrument_uid, ip.party_id, nullif(coalesce(p.org_name_norm, ''), ''),
                   name_key(p.raw_name), 'secured_party'
            FROM d_ip ip JOIN d_party p ON p.party_id = ip.party_id
            WHERE ip.role = 'creditor'
              AND ip.instrument_uid IN (SELECT instrument_uid FROM d_inst
                                        WHERE doc_type = 'FIXTURE_FILING' {restricted})
              AND ip.instrument_uid NOT IN (SELECT claim_uid FROM claim_creditor)
            {lenders}
        )
    ) WHERE key IN (SELECT key FROM deb)
), many AS MATERIALIZED (
    SELECT c.key, c.records, c.roles, c.party_id
    FROM (SELECT key, count(DISTINCT uid) AS records, min(party_id) AS party_id,
                 string_agg(DISTINCT role, '; ' ORDER BY role) AS roles
          FROM cred GROUP BY key) c
    JOIN (SELECT key, count(*) AS parties FROM deb GROUP BY key) d ON d.key = c.key
    WHERE c.records * d.parties > {pairs_max}
), own AS (
    SELECT DISTINCT instrument_uid, party_id FROM debtors
), hits AS (
    SELECT d.party_id AS debtor_party_id, c.uid, c.party_id AS creditor_party_id, c.role
    FROM (SELECT * FROM deb WHERE key NOT IN (SELECT key FROM many)) d
    JOIN cred c ON c.key = d.key
    WHERE NOT EXISTS (SELECT 1 FROM own o WHERE o.instrument_uid = c.uid
                      AND o.party_id = d.party_id)
)
SELECT 'derived_facts.debtor_named_as_creditor' AS rule_id, 'party' AS subject_kind,
       debtor_party_id AS subject_id, 'instrument' AS related_kind, uid AS related_id,
       'debtor_named_as_creditor' AS fact, NULL::DOUBLE AS value_num,
       string_agg(DISTINCT role, '; ' ORDER BY role) AS value_text,
       [debtor_party_id, uid, min(creditor_party_id)] AS citations
FROM hits GROUP BY debtor_party_id, uid
UNION ALL
SELECT 'derived_facts.debtor_named_as_creditor', 'party', d.party_id, NULL, NULL,
       'debtor_named_as_creditor', max(m.records), max(m.roles), [d.party_id, min(m.party_id)]
FROM deb d JOIN many m ON m.key = d.key GROUP BY d.party_id;
"""
DEBTOR_AS_LENDER_SQL = """
    UNION ALL
    SELECT ip.instrument_uid, ip.party_id, nullif(coalesce(p.org_name_norm, ''), ''),
           name_key(p.raw_name), 'lender'
    FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
    WHERE ip.role = 'lender'
"""

# A mortgage whose borrower has a debtor's name (same rule as lender_related_to_debtor) on a
# parcel the debtor neither owns of record (no owner of the parcel has the debtor's name) nor
# is matched to: the parcels, as value_text. Name only; who holds title is the roll's word.
# Settled per name and parcel first, and only then per debtor: a common name has thousands of
# debtors, and New York has 12 million owner records.
BORROWER_NOT_OWNER_SQL = """
INSERT INTO df_rows BY NAME
WITH deb AS MATERIALIZED (
    SELECT DISTINCT party_id, df_who(party_kind, name_key, org_name_norm) AS who FROM debtors
), pn AS MATERIALIZED (  -- each printed name normalized once
    SELECT raw_name, party_kind, org_name_norm,
           df_who(party_kind, name_key(raw_name), org_name_norm) AS who
    FROM (SELECT DISTINCT raw_name, party_kind, org_name_norm FROM m_party)
    WHERE df_who(party_kind, name_key(raw_name), org_name_norm) IN (SELECT who FROM deb)
), bp AS MATERIALIZED (
    SELECT DISTINCT p.party_id, pn.who
    FROM m_party p JOIN pn ON pn.raw_name = p.raw_name
                          AND pn.party_kind IS NOT DISTINCT FROM p.party_kind
                          AND pn.org_name_norm IS NOT DISTINCT FROM p.org_name_norm
), bor AS MATERIALIZED (
    SELECT ip.instrument_uid, bp.who, min(ip.party_id) AS party_id
    FROM m_ip ip JOIN bp ON bp.party_id = ip.party_id
    WHERE ip.role = 'borrower' GROUP BY ip.instrument_uid, bp.who
), lot AS MATERIALIZED (
    SELECT DISTINCT instrument_uid, parcel_uid FROM m_lot
    WHERE instrument_uid IN (SELECT instrument_uid FROM bor)
      AND parcel_uid IN (SELECT parcel_uid FROM owners)
), own AS MATERIALIZED (
    SELECT DISTINCT parcel_uid, df_who(party_kind, name_key, org_name_norm) AS who FROM owners
    WHERE parcel_uid IN (SELECT parcel_uid FROM lot)
), elsewhere AS MATERIALIZED (
    SELECT b.instrument_uid, b.who, b.party_id, l.parcel_uid
    FROM bor b JOIN lot l ON l.instrument_uid = b.instrument_uid
    WHERE NOT EXISTS (SELECT 1 FROM own o WHERE o.parcel_uid = l.parcel_uid AND o.who = b.who)
), hit AS (
    SELECT e.instrument_uid, d.party_id AS debtor_party_id, e.party_id AS borrower_party_id,
           e.parcel_uid
    FROM elsewhere e JOIN deb d ON d.who = e.who
    WHERE NOT EXISTS (SELECT 1 FROM df_auto a WHERE a.party_id = d.party_id
                      AND a.parcel_uid = e.parcel_uid)
)
SELECT 'derived_facts.debtor_borrower_not_owner' AS rule_id, 'instrument' AS subject_kind,
       instrument_uid AS subject_id, 'party' AS related_kind, debtor_party_id AS related_id,
       'debtor_borrower_not_owner' AS fact,
       string_agg(DISTINCT parcel_uid, '; ' ORDER BY parcel_uid) AS value_text,
       [instrument_uid, debtor_party_id, min(borrower_party_id)] AS citations
FROM hit WHERE debtor_party_id IS NOT NULL
GROUP BY instrument_uid, debtor_party_id;
"""

# A deed into a party with the lender's name (same rule) on the parcel of a mortgage on a
# debtor's matched parcel, on or after the mortgage: days from the mortgage to the deed.
LENDER_TOOK_TITLE_SQL = """
INSERT INTO df_rows BY NAME
WITH mp AS (
    SELECT DISTINCT s.instrument_uid AS mortgage_uid, s.parcel_uid
    FROM mortgage_status s JOIN df_auto a ON a.parcel_uid = s.parcel_uid
), lend AS (
    SELECT DISTINCT ip.instrument_uid, ip.party_id,
           df_who(p.party_kind, name_key(p.raw_name), p.org_name_norm) AS who
    FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
    WHERE ip.role = 'lender' AND ip.instrument_uid IN (SELECT mortgage_uid FROM mp)
), mon AS (
    SELECT instrument_uid, min(recorded_on) AS lent_on FROM m_inst
    WHERE instrument_uid IN (SELECT mortgage_uid FROM mp) GROUP BY 1
), l AS MATERIALIZED (  -- each lender on its parcels first, then the deeds there: never every
                        -- mortgage of a bank by every deed to that bank
    SELECT mp.mortgage_uid, mp.parcel_uid, l.party_id, l.who, mon.lent_on
    FROM mp JOIN lend l ON l.instrument_uid = mp.mortgage_uid
    JOIN mon ON mon.instrument_uid = mp.mortgage_uid WHERE l.who IS NOT NULL
)
SELECT 'derived_facts.lender_took_title_days_after' AS rule_id, 'instrument' AS subject_kind,
       l.mortgage_uid AS subject_id, 'instrument' AS related_kind, n.deed_uid AS related_id,
       'lender_took_title_days_after' AS fact,
       min(date_diff('day', l.lent_on, e.deed_on)) AS value_num,
       [l.mortgage_uid, n.deed_uid, min(l.party_id)] AS citations
FROM l JOIN df_deed_name n ON n.parcel_uid = l.parcel_uid AND n.role = 'grantee' AND n.who = l.who
JOIN df_deed e ON e.deed_uid = n.deed_uid
WHERE e.deed_on >= l.lent_on
GROUP BY l.mortgage_uid, n.deed_uid;
"""

# The lender is a company the debtor is linked to at confirmed level (entities, auto rule).
INSIDER_COMPANY_SQL = {
    "company_debtor": """
    UNION
    SELECT debtor_party_id, 'debtor_company', sos_id FROM debtor_companies
    WHERE decision = 'auto'
""",
    "company_lender": """
        UNION ALL
        SELECT l.instrument_uid, l.party_id, 'debtor_company', bk.sos_id
        FROM lend l JOIN biz_key_id bk ON bk.org_key = l.org
        WHERE bk.sos_id IN (SELECT sos_id FROM debtor_companies WHERE decision = 'auto')
""",
}

PEOPLE_SQL = """
-- The parcels linked to each person at confirmed level: auto matches, and parcels of the
-- companies an auto rule links the person to (entities.debtor_company_parcels).
CREATE OR REPLACE TEMP TABLE df_person_lot AS
SELECT DISTINCT so.person_id, m.parcel_uid
FROM match_subject m JOIN subject_of so ON so.subject = m.subject
WHERE m.decision = 'auto' AND m.parcel_uid IS NOT NULL;
{company_lots}
-- Each listed owner source's current land use code of those parcels, read with its code
-- table; a code the table does not define (published) has no row: its land use is unknown.
CREATE OR REPLACE TEMP TABLE parcel_land_use AS
WITH c AS (
    SELECT DISTINCT p.parcel_uid, p.source_id, trim(p.land_use_code) AS land_use_code
    FROM df_parcel p
    WHERE p.superseded_at IS NULL AND trim(coalesce(p.land_use_code, '')) <> ''
      AND p.parcel_uid IN (SELECT parcel_uid FROM df_person_lot)
)
SELECT c.parcel_uid, c.source_id, c.land_use_code,
       regexp_full_match(c.land_use_code, r.pattern) AS residential,
       CASE WHEN r.manufactured IS NOT NULL
                 AND regexp_full_match(c.land_use_code, r.manufactured) THEN true
       END AS manufactured_home,
       r.code_table
FROM c JOIN df_res r ON r.source_id = c.source_id
WHERE r.published IS NULL OR regexp_full_match(c.land_use_code, r.published)
ORDER BY c.parcel_uid, c.source_id, c.land_use_code;
CREATE OR REPLACE TEMP TABLE df_land AS
SELECT parcel_uid, bool_or(residential) AS residential
FROM parcel_land_use
GROUP BY parcel_uid;
CREATE OR REPLACE TEMP TABLE df_home AS
SELECT parcel_uid, arg_max(homestead, tax_year) AS homestead FROM o_assess
WHERE homestead IS NOT NULL AND tax_year IS NOT NULL
  AND parcel_uid IN (SELECT parcel_uid FROM df_land WHERE residential)
GROUP BY parcel_uid;
CREATE OR REPLACE TEMP TABLE df_person_res AS
SELECT pl.person_id,
       list(DISTINCT pl.parcel_uid ORDER BY pl.parcel_uid) AS considered,
       list(DISTINCT pl.parcel_uid ORDER BY pl.parcel_uid) FILTER (WHERE l.residential) AS res,
       count(DISTINCT pl.parcel_uid) FILTER (WHERE l.residential) AS n_res,
       count(DISTINCT split_part(pl.parcel_uid, '-', 1)) FILTER (WHERE l.residential)
           AS n_counties,
       count(DISTINCT pl.parcel_uid) FILTER (WHERE l.residential AND h.homestead) AS n_home,
       coalesce(bool_and(h.homestead IS NOT NULL) FILTER (WHERE l.residential), false)
           AS home_known
FROM df_person_lot pl JOIN df_land l USING (parcel_uid)
LEFT JOIN df_home h USING (parcel_uid)
GROUP BY pl.person_id;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.residential_parcels_owned' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'residential_parcels_owned' AS fact, n_res AS value_num,
       coalesce(res, considered) AS citations
FROM df_person_res;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.counties_with_parcels' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'counties_with_parcels' AS fact, n_counties AS value_num,
       coalesce(res, considered) AS citations
FROM df_person_res;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.homestead_exemption_parcels' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'homestead_exemption_parcels' AS fact, n_home AS value_num,
       res AS citations
FROM df_person_res WHERE n_res >= 1 AND home_known;
-- Per parcel linked at confirmed level: whether its latest assessment year with a homestead
-- value says homestead (a homestead exemption is on the parcel), any land use.
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.homestead_exemption_on_parcel' AS rule_id, 'parcel' AS subject_kind,
       parcel_uid AS subject_id, 'homestead_exemption_on_parcel' AS fact,
       arg_max(homestead, tax_year) AS value_bool, [parcel_uid] AS citations
FROM o_assess
WHERE homestead IS NOT NULL AND tax_year IS NOT NULL
  AND parcel_uid IN (SELECT parcel_uid FROM df_person_lot)
GROUP BY parcel_uid;
-- Court judgments naming one of each person's parties (each joint name is its own person).
CREATE OR REPLACE TEMP TABLE df_person_judg AS
SELECT DISTINCT so.person_id, d.debt_uid, d.released, d.assigned, d.renewed, r.last_on
FROM debtors x JOIN subjects s ON s.party_id = x.party_id
JOIN subject_of so ON so.subject = s.subject
JOIN df_debt d ON d.debt_uid = x.instrument_uid
LEFT JOIN (SELECT debt_uid, max(released_on) AS last_on FROM df_release GROUP BY 1) r
       ON r.debt_uid = d.debt_uid
WHERE d.legal_form = 'court_judgment';
CREATE OR REPLACE TEMP TABLE df_person_judg_sum AS
SELECT person_id, count(*) AS n, count(*) FILTER (WHERE released) AS n_sat,
       count(*) FILTER (WHERE assigned) AS n_assigned,
       count(*) FILTER (WHERE renewed) AS n_renewed,
       max(last_on) FILTER (WHERE released) AS last_on,
       list(debt_uid ORDER BY debt_uid) AS cites,
       list(debt_uid ORDER BY debt_uid) FILTER (WHERE released AND last_on IS NOT NULL)
           AS sat_cites
FROM df_person_judg GROUP BY person_id;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.judgments_against' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'judgments_against' AS fact, n AS value_num,
       cites AS citations
FROM df_person_judg_sum;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.judgments_satisfied' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'judgments_satisfied' AS fact, n_sat AS value_num,
       cites AS citations
FROM df_person_judg_sum;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.judgments_assigned' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'judgments_assigned' AS fact, n_assigned AS value_num,
       cites AS citations
FROM df_person_judg_sum;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.judgments_renewed' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'judgments_renewed' AS fact, n_renewed AS value_num,
       cites AS citations
FROM df_person_judg_sum;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.days_since_last_satisfaction' AS rule_id, 'entity' AS subject_kind,
       person_id AS subject_id, 'days_since_last_satisfaction' AS fact,
       date_diff('day', last_on, {as_of}) AS value_num, sat_cites AS citations
FROM df_person_judg_sum WHERE last_on IS NOT NULL;
"""

# Kinds of judgment_lien_filing that record a judgment (satisfactions, releases, assignments
# and vacaturs do not).
RECORDING_KINDS = ("docketed", "certified_copy", "abstract", "certificate", "transcript",
                   "renewal", "revival", "foreign_registration")  # fmt: skip
JLF_COLS = {"judgment_uid": V, "county_fips": V, "venue": V, "filing_kind": V,
            "filed_on": "DATE", "instrument_uid": V, "source_id": V}  # fmt: skip

# Where a judgment is recorded in land records. A court source answers "not recorded here"
# only for the counties whose land-record filings it loads (df_rec_cov): elsewhere the
# answer is unknown and no row is written.
JUDGMENT_RECORDING_SQL = """
CREATE OR REPLACE TEMP TABLE df_rec AS
SELECT judgment_uid, county_fips, min(filed_on) AS first_on
FROM (
    SELECT judgment_uid, county_fips, filed_on FROM df_jlf
    WHERE venue = 'land_records' AND filing_kind IN ({kinds})
    UNION ALL
    -- A court judgment, the only one of its case, whose case a recorded judgment names by its
    -- case number (instrument_case, equity.case_links): recorded where that document is.
    SELECT j.judgment_uid, f.county_fips, f.filed_on
    FROM df_ic ic
    JOIN (SELECT case_uid, min(judgment_uid) AS judgment_uid FROM df_jcase
          GROUP BY case_uid HAVING count(DISTINCT judgment_uid) = 1) j ON j.case_uid = ic.case_uid
    JOIN df_jlf f ON f.instrument_uid = ic.instrument_uid
    WHERE f.venue = 'land_records' AND f.filing_kind IN ({kinds})
)
GROUP BY judgment_uid, county_fips;
CREATE OR REPLACE TEMP TABLE df_rec_cov AS
SELECT DISTINCT source_id, county_fips FROM df_jlf WHERE venue = 'land_records';
INSERT INTO df_rows BY NAME
SELECT DISTINCT 'derived_facts.judgment_recorded_in_parcel_county' AS rule_id,
       'judgment' AS subject_kind, d.instrument_uid AS subject_id, 'parcel' AS related_kind,
       m.parcel_uid AS related_id, 'judgment_recorded_in_parcel_county' AS fact,
       r.judgment_uid IS NOT NULL AS value_bool, [d.instrument_uid, m.parcel_uid] AS citations
FROM matches m
JOIN debtors d ON d.instrument_uid = m.instrument_uid AND d.party_id = m.debtor_party_id
LEFT JOIN df_rec_cov c ON c.source_id = d.source_id AND c.county_fips = left(m.parcel_uid, 5)
LEFT JOIN df_rec r ON r.judgment_uid = d.instrument_uid AND r.county_fips = left(m.parcel_uid, 5)
WHERE m.decision = 'auto' AND m.parcel_uid IS NOT NULL AND d.doc_type = 'COURT_JUDGMENT'
  AND (c.county_fips IS NOT NULL OR r.judgment_uid IS NOT NULL);
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.counties_with_judgment_recorded' AS rule_id, 'entity' AS subject_kind,
       pj.person_id AS subject_id, 'counties_with_judgment_recorded' AS fact,
       count(DISTINCT r.county_fips) AS value_num,
       list(DISTINCT pj.debt_uid ORDER BY pj.debt_uid) AS citations
FROM df_person_judg pj
JOIN (SELECT DISTINCT instrument_uid, source_id FROM debtors) d ON d.instrument_uid = pj.debt_uid
LEFT JOIN df_rec r ON r.judgment_uid = pj.debt_uid
WHERE d.source_id IN (SELECT source_id FROM df_rec_cov)
   OR pj.person_id IN (SELECT pj2.person_id FROM df_person_judg pj2
                       JOIN df_rec r2 ON r2.judgment_uid = pj2.debt_uid)
GROUP BY pj.person_id;
"""

# A bankruptcy petition of a debt's debtor (equity.matching.bankruptcy: name matches, decision
# review): days from a deed the debtor granted, and from each debt, to the petition's filing.
PETITION_DEBT_SQL = """
INSERT INTO df_rows BY NAME
SELECT DISTINCT 'derived_facts.lien_recorded_days_before_petition.' || b.rule_id AS rule_id,
       d.debt_kind AS subject_kind, d.debt_uid AS subject_id, 'case' AS related_kind,
       b.case_uid AS related_id, 'lien_recorded_days_before_petition' AS fact,
       date_diff('day', d.debt_on, b.filed_on) AS value_num, [d.debt_uid, b.case_uid] AS citations
FROM df_debt d JOIN df_debtor o ON o.debt_uid = d.debt_uid
JOIN bankruptcy_flags b ON b.debtor_party_id = o.party_id
WHERE d.debt_on IS NOT NULL AND b.filed_on IS NOT NULL;
"""
PETITION_DEED_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.deed_days_before_petition.' || min(k.link) AS rule_id,
       'instrument' AS subject_kind, k.deed_uid AS subject_id, 'case' AS related_kind,
       b.case_uid AS related_id, 'deed_days_before_petition' AS fact,
       date_diff('day', e.deed_on, b.filed_on) AS value_num, [k.deed_uid, b.case_uid] AS citations
FROM df_link k JOIN df_debtor o ON o.debt_uid = k.debt_uid
JOIN bankruptcy_flags b ON b.debtor_party_id = o.party_id
JOIN df_deed e ON e.deed_uid = k.deed_uid
WHERE k.role = 'grantor' AND b.filed_on IS NOT NULL AND e.deed_on IS NOT NULL
GROUP BY k.deed_uid, b.case_uid, e.deed_on, b.filed_on;
"""

# The judgment's recordings in a county (df_rec, df_jlf) against the debtor's deeds there: a
# deed into a parcel of the county after the first recording, and a deed out recorded between
# two successive recordings of the same judgment (no lapse period applied).
JUDGMENT_DEED_SQL = """
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.parcel_acquired_days_after_judgment_recorded.' || min(k.link) AS rule_id,
       'judgment' AS subject_kind, r.judgment_uid AS subject_id, 'parcel' AS related_kind,
       k.parcel_uid AS related_id, 'parcel_acquired_days_after_judgment_recorded' AS fact,
       min(date_diff('day', r.first_on, e.deed_on)) AS value_num,
       [r.judgment_uid, k.parcel_uid, min(k.deed_uid)] AS citations
FROM df_rec r JOIN df_link k ON k.debt_uid = r.judgment_uid
                            AND left(k.parcel_uid, 5) = r.county_fips
JOIN df_deed e ON e.deed_uid = k.deed_uid
WHERE k.role = 'grantee' AND e.deed_on >= r.first_on
GROUP BY r.judgment_uid, k.parcel_uid;
CREATE OR REPLACE TEMP TABLE df_rec_gap AS
SELECT * FROM (
    SELECT judgment_uid, county_fips, filed_on, instrument_uid,
           lead(filed_on) OVER w AS next_on, lead(instrument_uid) OVER w AS next_uid
    FROM (SELECT DISTINCT judgment_uid, county_fips, filed_on, instrument_uid FROM df_jlf
          WHERE venue = 'land_records' AND filing_kind IN ({kinds}) AND filed_on IS NOT NULL)
    WINDOW w AS (PARTITION BY judgment_uid, county_fips ORDER BY filed_on, instrument_uid))
WHERE next_on > filed_on;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.deed_between_judgment_filings.' || min(k.link) AS rule_id,
       'instrument' AS subject_kind, k.deed_uid AS subject_id, 'judgment' AS related_kind,
       g.judgment_uid AS related_id, 'deed_between_judgment_filings' AS fact,
       date_diff('day', g.filed_on, e.deed_on) AS value_num,
       list_filter([k.deed_uid, g.judgment_uid, g.instrument_uid, g.next_uid],
                   lambda c: c IS NOT NULL) AS citations
FROM df_rec_gap g JOIN df_link k ON k.debt_uid = g.judgment_uid
                                AND left(k.parcel_uid, 5) = g.county_fips
JOIN df_deed e ON e.deed_uid = k.deed_uid
WHERE k.role = 'grantor' AND e.deed_on > g.filed_on AND e.deed_on < g.next_on
GROUP BY k.deed_uid, g.judgment_uid, g.instrument_uid, g.next_uid, g.filed_on, e.deed_on;
"""

COMPANY_LOTS_SQL = """
INSERT INTO df_person_lot
SELECT DISTINCT po.person_id, c.parcel_uid
FROM debtor_company_parcels c JOIN person_of po ON po.party_id = c.debtor_party_id
WHERE c.decision = 'auto' AND c.parcel_uid IS NOT NULL
EXCEPT SELECT person_id, parcel_uid FROM df_person_lot;
"""

CO_OWNER_SQL = """
INSERT INTO df_rows BY NAME
WITH pairs AS (
    SELECT DISTINCT m.parcel_uid, d.debt_uid, d.debt_kind
    FROM matches m JOIN df_debt d ON d.debt_uid = m.instrument_uid
    WHERE m.decision = 'auto' AND m.parcel_uid IS NOT NULL AND d.legal_form = 'court_judgment'
), split AS (
    SELECT DISTINCT party_id, parcel_uid FROM owners WHERE name_variant = 'joint'
), owner_names AS (
    -- Each owner name of the parcel: the joint names of a split owner string, else the name.
    SELECT o.parcel_uid, o.party_id,
           CASE WHEN o.party_kind = 'org' AND coalesce(o.org_name_norm, '') <> ''
                THEN 'o:' || o.org_name_norm
                WHEN name_words(o.name_key) >= 2 THEN 'p:' || o.name_key END AS who
    FROM owners o
    WHERE o.parcel_uid IN (SELECT parcel_uid FROM pairs)
      AND ((o.name_variant = 'joint')
           OR (o.name_variant IS NULL
               AND (o.party_id, o.parcel_uid) NOT IN (SELECT (party_id, parcel_uid) FROM split)))
), judgment_names AS (
    SELECT DISTINCT debt_uid, who FROM df_debtor
)
SELECT 'derived_facts.co_owner_on_same_judgment' AS rule_id, 'parcel' AS subject_kind,
       p.parcel_uid AS subject_id, p.debt_kind AS related_kind, p.debt_uid AS related_id,
       'co_owner_on_same_judgment' AS fact, bool_and(j.who IS NOT NULL) AS value_bool,
       [p.parcel_uid, p.debt_uid] AS citations
FROM pairs p JOIN owner_names o ON o.parcel_uid = p.parcel_uid
LEFT JOIN judgment_names j ON j.debt_uid = p.debt_uid AND j.who = o.who
GROUP BY p.parcel_uid, p.debt_kind, p.debt_uid
HAVING bool_and(o.who IS NOT NULL);
"""

OWNER_TENANCY_SQL = """
INSERT INTO df_rows BY NAME
SELECT DISTINCT 'derived_facts.owner_tenancy' AS rule_id, 'parcel' AS subject_kind,
       parcel_uid AS subject_id, 'owner_tenancy' AS fact, owner_tenancy AS value_text,
       [parcel_uid] AS citations
FROM matches
WHERE decision = 'auto' AND parcel_uid IS NOT NULL AND owner_tenancy IS NOT NULL;
"""

OWNER_SOURCES_SQL = """
INSERT INTO df_rows BY NAME
WITH s AS (
    SELECT DISTINCT s.parcel_uid, s.source_id, s.party_id,
           CASE WHEN p.party_kind = 'org' AND coalesce(p.org_name_norm, '') <> ''
                THEN 'o:' || p.org_name_norm
                WHEN name_key(p.raw_name) <> '' THEN 'p:' || name_key(p.raw_name) END AS who
    FROM df_snap s JOIN o_party p ON p.party_id = s.party_id
    WHERE s.superseded_at IS NULL AND s.source_id IS NOT NULL
      AND s.parcel_uid IN (SELECT parcel_uid FROM matches WHERE parcel_uid IS NOT NULL)
), per AS (
    SELECT parcel_uid, source_id,
           array_to_string(list(DISTINCT who ORDER BY who) FILTER (WHERE who IS NOT NULL), '|')
               AS names,
           list(DISTINCT party_id ORDER BY party_id) AS parties
    FROM s GROUP BY parcel_uid, source_id
)
SELECT 'derived_facts.owner_sources_disagree' AS rule_id, 'parcel' AS subject_kind,
       parcel_uid AS subject_id, 'owner_sources_disagree' AS fact,
       count(DISTINCT names) > 1 AS value_bool,
       list_concat([parcel_uid], list_sort(flatten(list(parties)))) AS citations
FROM per WHERE coalesce(names, '') <> ''
GROUP BY parcel_uid HAVING count(*) >= 2;
"""

NAME_FREQUENCY_SQL = """
CREATE OR REPLACE TEMP TABLE df_subject_party AS
SELECT party_id, min(df_who(party_kind, name_key, org_name_norm)) AS who FROM debtors
WHERE name_variant IS NULL AND NOT starts_with(party_id, 'owner-of:')
  AND df_who(party_kind, name_key, org_name_norm) IS NOT NULL
GROUP BY party_id;
CREATE OR REPLACE TEMP TABLE df_name_count AS
SELECT who, count(DISTINCT party_id) AS n FROM (
    SELECT party_id, df_who(party_kind, name_key(raw_name), org_name_norm) AS who
    FROM df_all_party)
WHERE who IN (SELECT who FROM df_subject_party) GROUP BY who;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.name_frequency_in_state' AS rule_id, 'party' AS subject_kind,
       s.party_id AS subject_id, 'name_frequency_in_state' AS fact, n.n AS value_num,
       [s.party_id] AS citations
FROM df_subject_party s JOIN df_name_count n USING (who);
"""

# Forced sales the run's sources list (forced_sale; today the surplus lists of
# equity.adapters.liens). Each sale is one row of facts: its claim deadline where the source
# prints one (deadline_basis 'document'; a deadline from a rule set is never used), its winning
# bid minus the amount of the lien or judgment it enforced, and, where the sale names that
# lien, its parcel and its date, the liens of record junior to it: on the parcel, recorded
# after the enforced lien and on or before the sale, and not released by a release recorded on
# or before the sale (a lien whose release is not loaded counts). The junior amounts are
# subtracted from the surplus only when every junior lien states one.
SALE_SQL = """
CREATE OR REPLACE TEMP TABLE df_sale AS
SELECT sale_uid, any_value(source_id) AS source_id, any_value(parcel_uid) AS parcel_uid,
       any_value(foreclosed_uid) AS foreclosed_uid,
       any_value(coalesce(held_on, scheduled_on)) AS sale_on,
       any_value(winning_bid) AS winning_bid, any_value(surplus_amount) AS surplus_amount,
       any_value(surplus_claim_deadline) FILTER (WHERE deadline_basis = 'document')
           AS deadline
FROM df_sale_v WHERE superseded_at IS NULL AND sale_uid IS NOT NULL
GROUP BY sale_uid;
CREATE OR REPLACE TEMP TABLE df_sale_inst AS
SELECT instrument_uid, min(recorded_on) AS recorded_on, max(principal_amount) AS amount
FROM ({insts}) GROUP BY instrument_uid;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.days_to_surplus_deadline.document' AS rule_id, 'sale' AS subject_kind,
       sale_uid AS subject_id, 'days_to_surplus_deadline' AS fact,
       date_diff('day', {as_of}, deadline) AS value_num, [sale_uid] AS citations
FROM df_sale WHERE deadline IS NOT NULL AND {as_of} IS NOT NULL;
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.winning_bid_minus_debt' AS rule_id, 'sale' AS subject_kind,
       s.sale_uid AS subject_id, 'instrument' AS related_kind, s.foreclosed_uid AS related_id,
       'winning_bid_minus_debt' AS fact,
       s.winning_bid - coalesce({lien_amount}, i.amount) AS value_num,
       [s.sale_uid, s.foreclosed_uid] AS citations
FROM df_sale s LEFT JOIN df_sale_inst i ON i.instrument_uid = s.foreclosed_uid
WHERE s.winning_bid IS NOT NULL AND coalesce({lien_amount}, i.amount) IS NOT NULL;
"""

JUNIOR_SQL = """
CREATE OR REPLACE TEMP TABLE df_sale_ok AS
SELECT s.*, f.recorded_on AS foreclosed_on
FROM df_sale s JOIN df_sale_inst f ON f.instrument_uid = s.foreclosed_uid
WHERE s.parcel_uid IS NOT NULL AND s.sale_on IS NOT NULL AND f.recorded_on IS NOT NULL;
CREATE OR REPLACE TEMP TABLE df_junior AS
SELECT DISTINCT s.sale_uid, l.lien_uid, l.amount
FROM df_sale_ok s
JOIN lien_status l ON l.parcel_uid = s.parcel_uid
JOIN df_sale_inst i ON i.instrument_uid = l.lien_uid
LEFT JOIN df_sale_inst r ON r.instrument_uid = l.release_uid
WHERE l.lien_uid NOT IN (s.sale_uid, s.foreclosed_uid)
  AND i.recorded_on > s.foreclosed_on AND i.recorded_on <= s.sale_on
  AND NOT (l.status = 'release_matched' AND coalesce(r.recorded_on <= s.sale_on, true));
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.surplus_minus_junior_liens' AS rule_id, 'sale' AS subject_kind,
       s.sale_uid AS subject_id, 'instrument' AS related_kind, s.foreclosed_uid AS related_id,
       'surplus_minus_junior_liens' AS fact,
       s.surplus_amount - coalesce(sum(j.amount), 0) AS value_num,
       list_concat([s.sale_uid, s.foreclosed_uid],
                   coalesce(list(j.lien_uid ORDER BY j.lien_uid)
                            FILTER (WHERE j.lien_uid IS NOT NULL), [])) AS citations
FROM df_sale_ok s LEFT JOIN df_junior j ON j.sale_uid = s.sale_uid
WHERE s.surplus_amount IS NOT NULL
GROUP BY s.sale_uid, s.foreclosed_uid, s.surplus_amount
HAVING count(j.lien_uid) = count(j.amount);
-- Only for sales whose list prints surplus claims (a surplus_claim row from the same source).
INSERT INTO df_rows BY NAME
SELECT 'derived_facts.junior_liens_without_surplus_claim' AS rule_id, 'sale' AS subject_kind,
       s.sale_uid AS subject_id, 'instrument' AS related_kind, s.foreclosed_uid AS related_id,
       'junior_liens_without_surplus_claim' AS fact,
       count(j.lien_uid) FILTER (WHERE NOT EXISTS (
           SELECT 1 FROM df_sclaim c
           WHERE c.sale_uid = s.sale_uid AND c.basis_uid = j.lien_uid)) AS value_num,
       list_concat([s.sale_uid, s.foreclosed_uid],
                   coalesce(list(j.lien_uid ORDER BY j.lien_uid)
                            FILTER (WHERE j.lien_uid IS NOT NULL), [])) AS citations
FROM df_sale_ok s LEFT JOIN df_junior j ON j.sale_uid = s.sale_uid
WHERE s.source_id IN (SELECT source_id FROM df_sclaim WHERE source_id IS NOT NULL)
GROUP BY s.sale_uid, s.foreclosed_uid;
"""

FINAL_SQL = """
COPY (
SELECT substr(sha256($run_id || '|' || rule_id || '|' || fact || '|' || subject_kind || ':'
                     || subject_id || '|' || coalesce(related_kind || ':' || related_id, '')
                     || '|' || coalesce(value_text, '')), 1, 32) AS row_id,
       $run_id AS run_id, rule_id, $version AS rule_version, subject_kind, subject_id,
       related_kind, related_id, fact, value_num, value_bool, value_date, value_text,
       CAST($as_of AS DATE) AS as_of, to_json(citations) AS citations
FROM df_all
ORDER BY subject_kind, subject_id, related_kind, related_id, rule_id, value_text
) TO '{path}' (FORMAT PARQUET, COMPRESSION ZSTD);
"""


def _date_sql(as_of: dt.date | None) -> str:
    return "NULL::DATE" if as_of is None else f"DATE '{as_of.isoformat()}'"


def _max_date(con: duckdb.DuckDBPyConnection, tables: list[tuple[str, str]]) -> dt.date | None:
    best: dt.date | None = None
    for table, col in tables:
        if not _table_exists(con, table):
            continue
        row = con.execute(f"SELECT max({col}) FROM {table}").fetchone()  # noqa: S608 - constants
        if row and row[0] is not None and (best is None or row[0] > best):
            best = row[0]
    return best


def _release_unmatched(con: duckdb.DuckDBPyConnection, mortgages: bool) -> None:
    insts = "SELECT instrument_uid, doc_type FROM d_inst"
    refs = "SELECT from_uid, to_uid, ref_type FROM d_ref"
    if mortgages:
        insts += " UNION ALL SELECT instrument_uid, doc_type FROM m_inst"
        if _table_exists(con, "m_ref"):
            refs += " UNION ALL SELECT from_uid, to_uid, ref_type FROM m_ref"
    matched = (
        "SELECT release_uid FROM lien_status WHERE release_uid IS NOT NULL"
        if _table_exists(con, "lien_status")
        else "SELECT NULL::VARCHAR WHERE false"
    )
    con.execute(RELEASE_UNMATCHED_SQL.format(insts=insts, refs=refs, matched=matched))


def _sales(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], mortgages: bool,
           on: str) -> None:  # fmt: skip
    """The forced-sale facts (SALE_SQL, JUNIOR_SQL) over the sources' forced_sale rows."""
    _view(con, "df_sale_v", lake, sorted(set(sources)), "forced_sale", SALE_COLS)
    _view(con, "df_sclaim_v", lake, sorted(set(sources)), "surplus_claim", SURPLUS_CLAIM_COLS)
    con.execute("CREATE OR REPLACE TEMP TABLE df_sclaim AS SELECT DISTINCT sale_uid, "
                "source_id, basis_uid FROM df_sclaim_v WHERE superseded_at IS NULL")  # fmt: skip
    cols = "instrument_uid, recorded_on, principal_amount"
    insts = f"SELECT {cols} FROM d_inst"  # noqa: S608 - constants
    if mortgages:
        insts += f" UNION ALL SELECT {cols} FROM m_inst"  # noqa: S608 - constants
    liens = _table_exists(con, "lien_status")
    lien_amount = ("(SELECT max(amount) FROM lien_status x WHERE x.lien_uid = s.foreclosed_uid)"
                   if liens else "NULL::DOUBLE")  # fmt: skip
    con.execute(SALE_SQL.format(insts=insts, as_of=on, lien_amount=lien_amount))
    if liens:
        con.execute(JUNIOR_SQL)


def compute(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    folder: Path,
    sources: list[str],
    owner_sources: list[str],
    deed_sources: list[str] | None = None,
    court_sources: list[str] | None = None,
    registry_sources: list[str] | None = None,
    mortgage_sources: list[str] | None = None,
    config_dir: Path | None = None,
) -> None:
    """Build `derived_fact` on a connection that has run resolve.match and the optional steps
    (entities, transfers, equity, lien_status) for the given sources. `sources` is every
    source the run reads (for name_frequency_in_state and the run id). The rows go to Parquet
    files in `folder` as they are made, and `derived_fact` is a view of the sorted ones: New
    York has 40 million, which memory and temp space do not hold beside the working tables."""
    residential, name_order = classifications(config_dir)
    tables = land_use_tables(config_dir)
    attrs, _restricted = kind_attributes()
    kinds = debt_kinds()
    made = folder / "df_rows"  # fact=<fact>/<part>.parquet
    parts = 0

    def flush() -> None:
        nonlocal parts
        parts += 1
        con.execute(
            f"COPY df_rows TO '{made.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, "
            f"PARTITION_BY (fact), OVERWRITE_OR_IGNORE, FILENAME_PATTERN 'part{parts}_{{i}}')"
        )
        con.execute(ROWS_SQL)  # an empty df_rows again

    con.execute(ROWS_SQL)
    con.execute("CREATE OR REPLACE TEMP TABLE df_kind (source_id VARCHAR, legal_form VARCHAR)")
    rows = sorted((s, attrs[k]["legal_form"]) for s, k in kinds.items() if k in attrs)
    if rows:
        con.executemany("INSERT INTO df_kind VALUES (?, ?)", rows)
    con.execute(DEBT_SQL)
    claim_events.build(con, lake, sorted(set(sources) | set(court_sources or [])), "df_claim",
                       config_dir)  # fmt: skip
    con.execute(CLAIM_SQL)
    deeds = bool(deed_sources) and _table_exists(con, "deed_inst")
    mortgages = bool(mortgage_sources) and _table_exists(con, "lien_status")
    as_of = _max_date(con, [("debtors", "recorded_on")]
                      + ([("deed_inst", "recorded_on")] if deeds else [])
                      + ([("m_inst", "recorded_on")] if mortgages else []))  # fmt: skip
    on = _date_sql(as_of)
    con.execute(f"CREATE OR REPLACE TEMP TABLE df_as_of AS SELECT {on} AS as_of")
    con.execute(LIEN_SQL.format(as_of=on))
    con.execute(LIS_PENDENS_SQL.format(as_of=on))
    if _table_exists(con, "lots"):
        con.execute(LOTS_UNMATCHED_SQL)
    flush()  # after LOTS_UNMATCHED_SQL, which corrects rows already made
    if mortgages:
        _view(con, "df_maturity", lake, mortgage_sources or [], "instrument", MATURITY_COLS)
        con.execute(MORTGAGE_SQL.format(as_of=on))
        if _table_exists(con, "m_ref"):
            refs = ", ".join(f"'{t}'" for t in LATER_REF_TYPES)
            con.execute(LATER_INSTRUMENT_SQL.format(ref_types=refs))
            con.execute(CHAIN_SQL)
        con.execute(SAME_LENDER_SQL)
        related = (
            INSIDER_COMPANY_SQL
            if _table_exists(con, "debtor_companies") and _table_exists(con, "biz_key_id")
            else dict.fromkeys(INSIDER_COMPANY_SQL, "")
        )
        _view(con, "df_m_addr", lake, mortgage_sources or [], "address", ADDR_COLS)
        con.execute(INSIDER_LENDER_SQL.format(**related))
        con.execute(BORROWER_NOT_OWNER_SQL)
        if any(related.values()):
            con.execute(LENDER_REGISTRY_SQL)
        flush()
    if all(_table_exists(con, t) for t in ("claims", "claim_creditor", "biz_key_id")):
        con.execute(HOLDER_REGISTRY_SQL)
    if all(_table_exists(con, t) for t in ("claims", "claim_creditor")):
        lenders = DEBTOR_AS_LENDER_SQL if mortgages else ""
        restricted = restricted_filter().replace(" i.source_id", " source_id")
        con.execute(DEBTOR_AS_CREDITOR_SQL.format(
            lenders=lenders, restricted=restricted, pairs_max=CREDITOR_PAIRS_MAX))  # fmt: skip
        lp_mortgages = LP_MORTGAGE_SQL if mortgages and _table_exists(con, "m_ref") else ""
        con.execute(LIS_PENDENS_HOLDER_SQL.format(mortgages=lp_mortgages))
    _release_unmatched(con, mortgages)
    flush()
    if deeds:
        stop = ", ".join(f"'{w}'" for w in STOP)
        con.execute(SURNAME_MACRO.format(stop=stop))
        con.execute("CREATE OR REPLACE TEMP TABLE df_name_order (source_id VARCHAR, "
                    "name_order VARCHAR)")  # fmt: skip
        if name_order:
            con.executemany("INSERT INTO df_name_order VALUES (?, ?)", sorted(name_order.items()))
        _view(con, "df_deed_addr", lake, deed_sources or [], "address")
        con.execute(DEED_SQL)
        if court_sources:
            _view(con, "df_case_v", lake, court_sources, "court_case", CASE_COLS)
            _view(con, "df_judg_v", lake, court_sources, "judgment")
            _view(con, "df_cp_v", lake, court_sources, "case_party")
            _view(con, "df_cparty_v", lake, court_sources, "party")
            con.execute(SUIT_SQL)
        con.execute(TRANSFER_SQL)
        con.execute(RESALE_SQL)
        _view(con, "df_snap", lake, owner_sources, "owner_snapshot", SNAP_COLS)
        con.execute("CREATE OR REPLACE TEMP TABLE df_list_date "
                    "(source_id VARCHAR, county VARCHAR, own_date DATE)")  # fmt: skip
        if dates := [(s, c, d.at(c).first_day) for s, d in owner_dates.load().items()
                     for c in ("", *d.counties)]:  # fmt: skip
            con.executemany("INSERT INTO df_list_date VALUES (?, ?, ?)", dates)
        con.execute(STILL_MAILING_SQL)
        if registry_sources and _table_exists(con, "company_people"):
            _view(con, "df_role", lake, registry_sources, "business_role", ROLE_COLS)
            _view(con, "df_biz", lake, registry_sources, "business", BIZ_COLS)
            con.execute(REGISTRY_SQL)
        con.execute(LIEN_PARCEL_SQL)
        if mortgages:
            con.execute(NEW_MORTGAGE_SQL)
            con.execute(LENDER_TOOK_TITLE_SQL)
            con.execute(SAME_DAY_DEED_SQL)
        flush()
    if (registry_sources and _table_exists(con, "company_people")
            and _table_exists(con, "debtor_companies")):  # fmt: skip
        if not deeds:
            _view(con, "df_biz", lake, registry_sources, "business", BIZ_COLS)
        roles = ", ".join(f"'{r}'" for r in CONTROL_ROLES)
        con.execute(SUCCESSOR_SQL.format(roles=roles))
        con.execute(CONTROL_COUNT_SQL.format(roles=roles))
    if _table_exists(con, "debtor_company_parcels"):
        con.execute(COMPANY_SITUS_SQL)
    if patterns := obligor_classes(config_dir):
        con.execute(obligor_sql(patterns))
    _view(con, "df_parcel", lake, owner_sources, "parcel", PARCEL_COLS)
    con.execute("CREATE OR REPLACE TEMP TABLE df_res (source_id VARCHAR, pattern VARCHAR, "
                "manufactured VARCHAR, published VARCHAR, code_table VARCHAR)")  # fmt: skip
    if residential:
        con.executemany("INSERT INTO df_res VALUES (?, ?, ?, ?, ?)", [
            (src, pat, *_extras(tables.get(src), pat)) for src, pat in sorted(residential.items())
        ])  # fmt: skip
    company = COMPANY_LOTS_SQL if _table_exists(con, "debtor_company_parcels") else ""
    con.execute(PEOPLE_SQL.format(company_lots=company, as_of=on))
    if _table_exists(con, "owners"):
        con.execute(OWNER_SITUS_SQL)
    _view(con, "df_situs", lake, owner_sources, "parcel", SITUS_COLS)
    _view(con, "df_geo", lake, [GEOCODER[0]], GEOCODER[1], GEO_COLS)
    con.execute(PLACE_SQL)
    _view(con, "df_fac", lake, [PLANTS[0]], PLANTS[1], FAC_COLS)
    con.execute(NEAREST_PLANT_SQL)
    _view(con, "df_qoz", lake, [QOZ[0]], QOZ[1], QOZ_COLS)
    row = con.execute("SELECT count(*) FROM df_qoz WHERE vintage = 'qoz_2027'").fetchone()
    if row is not None and row[0] > 0:
        con.execute(QOZ_SQL)
    # Court sources' filings, and the recorded judgments of the recorder sources the run reads
    # (equity.judgment_filings: judgment_uid = the recorded instrument).
    filing_sources = sorted(set(sources) | set(court_sources or []))
    _view(con, "df_jlf", lake, filing_sources, "judgment_lien_filing", JLF_COLS)
    _view(
        con, "df_ic", lake, filing_sources, "instrument_case", {"instrument_uid": V, "case_uid": V}
    )
    _view(
        con, "df_jcase", lake, court_sources or [], "judgment", {"judgment_uid": V, "case_uid": V}
    )
    recording = ", ".join(f"'{k}'" for k in RECORDING_KINDS)
    con.execute(JUDGMENT_RECORDING_SQL.format(kinds=recording))
    if deeds:
        con.execute(JUDGMENT_DEED_SQL.format(kinds=recording))
    if _table_exists(con, "bankruptcy_flags"):
        con.execute(PETITION_DEBT_SQL)
        if deeds:
            con.execute(PETITION_DEED_SQL)
    con.execute(CO_OWNER_SQL)
    if "owner_tenancy" in {c[0] for c in con.execute("DESCRIBE matches").fetchall()}:
        con.execute(OWNER_TENANCY_SQL)
    if not deeds:
        _view(con, "df_snap", lake, owner_sources, "owner_snapshot", SNAP_COLS)
    con.execute(OWNER_SOURCES_SQL)
    _sales(con, lake, sources, mortgages, on)
    _view(con, "df_all_party", lake, sorted(set(sources)), "party")
    con.execute(NAME_FREQUENCY_SQL)
    flush()
    # The working tables are done with; the final sorts need their temp space.
    used = [r[0] for r in con.execute(
        "SELECT table_name FROM duckdb_tables() WHERE starts_with(table_name, 'df_') "
        "AND table_name <> 'df_as_of'").fetchall()]  # fmt: skip
    drop_tables(con, *used)
    values = {"run_id": run_id(as_of, sources), "version": RULE_VERSION, "as_of": as_of}
    done: list[str] = []
    for part in sorted(made.glob("fact=*")):  # one fact at a time, each freed once sorted
        con.execute("CREATE OR REPLACE TEMP VIEW df_all AS SELECT * FROM read_parquet("  # noqa: S608
                    f"'{part.as_posix()}/*.parquet', hive_partitioning = true, "
                    "hive_types = {'fact': VARCHAR})")  # fmt: skip
        path = (folder / f"derived_fact_{len(done)}.parquet").as_posix()
        con.execute(FINAL_SQL.format(path=path), values)
        done.append(path)
        shutil.rmtree(part)
    whole = (folder / "derived_fact.parquet").as_posix()
    if not done:  # no facts: an empty table
        con.execute(ROWS_SQL.replace("df_rows", "df_all"))
        con.execute(FINAL_SQL.format(path=whole), values)
    else:
        con.execute(f"COPY (SELECT * FROM read_parquet({done})) TO '{whole}' "  # noqa: S608
                    "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    for path in done:
        Path(path).unlink()
    con.execute(f"CREATE TEMP VIEW derived_fact AS SELECT * FROM read_parquet('{whole}')")  # noqa: S608


def _extras(table: LandUseTable | None, pattern: str) -> tuple[str | None, str | None, str | None]:
    """(manufactured_home, published, table) of a source's code table, when the table is the
    one whose residential pattern is used; nothing otherwise."""
    if table is None or table.residential != pattern:
        return None, None, None
    return table.manufactured_home, table.published, table.table


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Counts only: rows per fact, and for yes/no facts how many say yes."""
    rows = con.execute(
        "SELECT fact, count(*), count(*) FILTER (WHERE value_bool) FROM derived_fact "
        "GROUP BY fact ORDER BY fact"
    ).fetchall()
    bools = {
        r[0] for r in con.execute(
            "SELECT DISTINCT fact FROM derived_fact WHERE value_bool IS NOT NULL").fetchall()
    }  # fmt: skip
    return {
        "derived_facts_by_fact": {f: n for f, n, _ in rows},
        "derived_facts_true": {f: t for f, _, t in rows if f in bools},
    }
