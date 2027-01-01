"""Every production adapter, registered in one place."""

from __future__ import annotations

from equity.adapters.acclaim import all_acclaim_adapters
from equity.adapters.ak.courts_civil_filed import AlaskaGeneralCivilFiled
from equity.adapters.al_dor_transcripts import AlabamaStateHeldTaxLand
from equity.adapters.ar.cosl_unsold import ArkansasUnsoldTaxParcels
from equity.adapters.assessment_ratios import (
    CTEqualizedGrandList,
    NYEqualizationRates,
    NYResidentialAssessmentRatios,
)

# REGISTRY is re-exported: importing it from here guarantees every adapter below is registered.
from equity.adapters.base import REGISTRY as REGISTRY
from equity.adapters.base import Adapter, register
from equity.adapters.benchmark_courts import all_benchmark_courts_adapters
from equity.adapters.berks_deeds import (
    BerksDeedTransactions,
    BerksPropertySales,
    BerksSheriffSaleResults,
)
from equity.adapters.berks_tax_sales import BerksTaxSaleSold
from equity.adapters.bis_davidson import bis_davidson_adapters
from equity.adapters.bis_lookup import bis_lookup_adapters
from equity.adapters.bis_namepick import bis_namepick_adapters
from equity.adapters.bristol_north import bristol_north_adapters
from equity.adapters.burlington_press import burlington_press_adapters
from equity.adapters.business_registry import all_registry_adapters
from equity.adapters.butler_tax_claim import (
    ButlerJudicialSales,
    ButlerRepositoryList,
    ButlerTaxSaleSurplus,
    ButlerUpsetSale,
)
from equity.adapters.caselook import all_caselook_adapters
from equity.adapters.caselook_courts import all_caselook_courts_adapters
from equity.adapters.caselook_forms import all_caselook_forms_adapters
from equity.adapters.ccs_asp import ccs_asp_adapters
from equity.adapters.cds_public_inquiry import cds_public_inquiry_adapters
from equity.adapters.centre_upset_sale import CentreUpsetSaleResults
from equity.adapters.clatsop_records import clatsop_records_adapters
from equity.adapters.clerktrack import clerktrack_adapters
from equity.adapters.co_charity_people import ColoradoCharityPeople
from equity.adapters.co_delinquent import ColoradoDelinquentTaxpayers
from equity.adapters.co_ucc import ColoradoUCC
from equity.adapters.code_links import NJMunicipalCodeLinks
from equity.adapters.cogov_index import cogov_index_adapters
from equity.adapters.compiled_idx import compiled_idx_adapters
from equity.adapters.computer_arts import computer_arts_adapters
from equity.adapters.cott_esearch import cott_esearch_adapters
from equity.adapters.countysuite import all_countysuite_adapters
from equity.adapters.countysuite_listing import all_countysuite_listing_adapters
from equity.adapters.countysuite_sales import countysuite_sale_adapters
from equity.adapters.courtview_eservices import all_courtview_adapters
from equity.adapters.courtview_municipal import all_courtview_municipal_adapters
from equity.adapters.csv_parcels import all_csv_parcel_adapters
from equity.adapters.ctrack_judgments import all_ctrack_judgment_adapters
from equity.adapters.dc_business import DCBusiness
from equity.adapters.death_records import (
    CookBurials,
    CookHeightsCrematory,
    CookIndigentCremations,
    CookUnclaimedPersons,
)
from equity.adapters.deeds import all_deed_adapters
from equity.adapters.dts_paxworld import dts_paxworld_adapters
from equity.adapters.duprocess import duprocess_adapters
from equity.adapters.dutchess_clerk import dutchess_clerk_adapters
from equity.adapters.eagleweb import eagleweb_adapters
from equity.adapters.eagleweb_filing import eagleweb_filing_adapters
from equity.adapters.eagleweb_guest import eagleweb_guest_adapters
from equity.adapters.eagleweb_liber import eagleweb_liber_adapters
from equity.adapters.eagleweb_list import eagleweb_list_adapters
from equity.adapters.edoctec_records import edoctec_records_adapters
from equity.adapters.edoctec_webforms import edoctec_webforms_adapters
from equity.adapters.elite_tax_sales import elite_tax_sale_adapters
from equity.adapters.fayette_transfers import FayettePropertyTransfers
from equity.adapters.federal.census_acs import CensusAcs5
from equity.adapters.federal.cms_lists import CMSOptOutAffidavits, CMSRevokedProviders
from equity.adapters.federal.cms_nppes import CMSNPPES
from equity.adapters.federal.cms_open_payments import CMSOpenPayments
from equity.adapters.federal.courtlistener_bankruptcy import CourtListenerBankruptcyDockets
from equity.adapters.federal.courtlistener_dockets import CourtListenerDockets
from equity.adapters.federal.courtlistener_registrations import CourtListenerJudgmentRegistrations
from equity.adapters.federal.dol_form5500 import DOLForm5500
from equity.adapters.federal.dol_whd import DOLWageHourCases
from equity.adapters.federal.ecf_rss import NDWVBankruptcyRSS, NDWVDistrictRSS, court_adapters
from equity.adapters.federal.eia import EIA860
from equity.adapters.federal.epa_echo import EPAAdministrativeOrders, EPAJudicialCases
from equity.adapters.federal.epa_frs import EPAFacilityOwners
from equity.adapters.federal.epa_sites import (
    EchoFacilities,
    EpaCimcBrownfields,
    EpaNplBoundaries,
    EpaNplSites,
)
from equity.adapters.federal.fcc_uls import FCC_ULS_ADAPTERS
from equity.adapters.federal.fda import FDADrugEstablishments
from equity.adapters.federal.fdic import FDICInstitutions, FDICLocations
from equity.adapters.federal.federal_register import FederalRegisterLoanSales, FederalRegisterRealty
from equity.adapters.federal.fema_nfhl import FemaNfhl
from equity.adapters.federal.fhfa_hpi import FhfaHpiTract, FhfaHpiZip5
from equity.adapters.federal.fjc_idb import FJCCivilJudgments
from equity.adapters.federal.fjc_idb_direct import FJCDirectCivilJudgments
from equity.adapters.federal.fmcsa import FMCSACarrierCensus
from equity.adapters.federal.fmcsa_li import FMCSALicensingInsurance
from equity.adapters.federal.fws_nwi import FwsNwi
from equity.adapters.federal.hhs_oig import HHSOIGExclusions
from equity.adapters.federal.hmda_lar import HmdaLar
from equity.adapters.federal.hud_fmr import HudFmr, HudSafmr
from equity.adapters.federal.hud_reo import HudFhaReo
from equity.adapters.federal.irs_990 import IRS990Officers
from equity.adapters.federal.irs_eo import IRSExemptOrgs
from equity.adapters.federal.irs_ptin import IRSPtinHolders
from equity.adapters.federal.lsc_evictions import LscEvictions
from equity.adapters.federal.msha import MSHAAssessedPenalties, MSHAMines
from equity.adapters.federal.ncua import NCUACreditUnions
from equity.adapters.federal.ofac import OFACSDN, OFACConsolidated
from equity.adapters.federal.overture_buildings import OvertureBuildings
from equity.adapters.federal.qoz_2018 import Qoz2018
from equity.adapters.federal.qoz_2027 import Qoz2027
from equity.adapters.federal.sba_chargeoffs import SBAChargeOffs
from equity.adapters.federal.sba_loans import SBA7a504Loans, SBAPPPLoans
from equity.adapters.federal.sba_ppp import SBAPPPChargeOffs
from equity.adapters.federal.sec_edgar import SECFormD, SECInsiders
from equity.adapters.federal.sec_iapd import SECInvestmentAdvisers
from equity.adapters.federal.sec_submissions import SECSubmissions
from equity.adapters.federal.senate_lda import LDAClients, LDALobbyists, LDARegistrants
from equity.adapters.federal.tiger_tracts import TigerTracts, TigerTracts2010
from equity.adapters.federal.tract_rel import TractRelationship2020
from equity.adapters.federal.usaspending import USASpendingRecipients
from equity.adapters.fl.citrus_civil import CitrusCivil
from equity.adapters.fl.dor_rolls import FL_DOR_ROLLS
from equity.adapters.fl.duval_sheriff_sales import DuvalSheriffWritSales
from equity.adapters.fl.hernando_civil import HernandoCivilFilings
from equity.adapters.fl.hernando_or import HernandoOfficialRecords
from equity.adapters.fl.hillsborough_civil import (
    HillsboroughCivilCases,
    HillsboroughCivilFilings,
    HillsboroughGarnishment,
)
from equity.adapters.fl.hillsborough_or import HillsboroughOfficialRecords
from equity.adapters.fl.palm_beach_sheriff_sales import PalmBeachSheriffWritSales
from equity.adapters.fl.putnam_or import PutnamOfficialRecords
from equity.adapters.fl.volusia_or import volusia_or_adapters
from equity.adapters.ga.richmond_civil import RichmondCivilJudgments
from equity.adapters.ga_clayton_courts import ClaytonCourtJudgments
from equity.adapters.ga_columbia_dockets import ColumbiaCourtJudgments
from equity.adapters.ga_dougherty_magistrate import (
    DoughertyMagistrateJudgments,
    OconeeMagistrateJudgments,
)
from equity.adapters.ga_magistrate_judgments import GeorgiaMagistrateJudgments
from equity.adapters.greenwood_docsearch import greenwood_docsearch_adapters
from equity.adapters.helion_drr import helion_drr_adapters
from equity.adapters.hi.honolulu_owners import HonoluluOwners
from equity.adapters.hi.maui_owners import MauiOwners
from equity.adapters.ia.polk_parcels import PolkCountyParcels
from equity.adapters.ia.polk_sheriff import PolkSheriffWrits
from equity.adapters.il.cook_parcels import CookCountyParcels
from equity.adapters.ims_probate import ims_probate_adapters
from equity.adapters.in_dlgf_parcels import IndianaDLGFParcels
from equity.adapters.in_hamilton_judgments import HamiltonJudgmentDockets
from equity.adapters.indiana_sdf import IndianaSalesDisclosures
from equity.adapters.infocon_prothonotary import all_infocon_adapters
from equity.adapters.issg_extract import all_issg_adapters
from equity.adapters.ky.fayette_index import FayetteRecorderIndex
from equity.adapters.ky.fayette_notebook import FayetteDailyNotebook
from equity.adapters.landmarkweb import landmarkweb_adapters
from equity.adapters.laserfiche_weblink import laserfiche_weblink_adapters
from equity.adapters.licenses import all_license_adapters
from equity.adapters.liens import all_lien_adapters
from equity.adapters.md_baltimore_citations import BaltimoreCitationLiens
from equity.adapters.md_prince_georges import PrinceGeorgesProperty
from equity.adapters.missoula_research import missoula_research_adapters
from equity.adapters.mn_ecrv import MnEcrv
from equity.adapters.mtcounty_webx import mtcounty_webx_adapters
from equity.adapters.name_changes import ColoradoNameChanges, ConnecticutNameChanges
from equity.adapters.nc_nwpub import nc_nwpub_adapters
from equity.adapters.ne_douglas_tax_liens import DouglasTaxLiens
from equity.adapters.nebraska_deeds_online import nebraska_deeds_online_adapters
from equity.adapters.newvision_browserview import browserview_adapters
from equity.adapters.nj.union_recorder_index import UnionRecorderIndex
from equity.adapters.nj_modiv import NewJerseyModivLenders
from equity.adapters.nj_sr1a import NewJerseySR1A
from equity.adapters.nv_clark_justice import all_nv_clark_justice_adapters
from equity.adapters.ny.acris import AcrisPersonalProperty, AcrisRealProperty
from equity.adapters.ny.condo_units import NycCondoUnits
from equity.adapters.ny.dof_charges import NYCPastDueCharges
from equity.adapters.ny.name_history import NYNameHistory
from equity.adapters.ny.westchester_judgments import WestchesterJudgments
from equity.adapters.ny.westchester_land import westchester_land_adapters
from equity.adapters.ny.westchester_pendency import WestchesterPendency
from equity.adapters.odyssey_public_access import all_odyssey_public_access_adapters
from equity.adapters.oh.hamilton_recorder_index import HamiltonRecorderIndex
from equity.adapters.or_delinquent import OregonDelinquentTaxpayers
from equity.adapters.osm_substations import OsmSubstations
from equity.adapters.pa.allegheny_assessments import AlleghenyAssessments
from equity.adapters.pa.carbon_journal import CarbonJournalMortgages
from equity.adapters.pa.legal_journal import all_legal_journal_adapters
from equity.adapters.pa.philadelphia_rtt import PhiladelphiaRTT
from equity.adapters.pa.susquehanna_journal import SusquehannaJournalDeeds
from equity.adapters.pa.wayne_journal import WayneJournal
from equity.adapters.pa.wayne_recordings import WayneRecordings
from equity.adapters.person_lists import all_person_list_adapters
from equity.adapters.pjm_queue import PJMInterconnectionQueue
from equity.adapters.psi_prothonotary import all_psi_adapters
from equity.adapters.recorderworks import recorderworks_adapters
from equity.adapters.ri_providence import ProvidenceTaxRoll
from equity.adapters.socrata_parcels import all_api_parcel_adapters
from equity.adapters.state_parcels import all_state_adapters
from equity.adapters.thecountyrecorder import thecountyrecorder_adapters
from equity.adapters.tn.davidson_circuit import DavidsonCircuit
from equity.adapters.tn.hamilton_delinquent import (
    HamiltonTNDelinquentTaxes,
    HamiltonTNPersonalPropertyTaxes,
)
from equity.adapters.tx.cad_roll_sources import CAD_ROLLS
from equity.adapters.tx.collin_taxroll import (
    CollinPersonalPropertyDelinquent,
    CollinTaxRollDelinquent,
)
from equity.adapters.tx.dallas_trw import (
    DallasMineralTaxDelinquent,
    DallasPersonalPropertyDelinquent,
    DallasTaxRollDelinquent,
)
from equity.adapters.tx.denton_taxroll import (
    DentonMineralTaxDelinquent,
    DentonPersonalPropertyDelinquent,
    DentonTaxRollDelinquent,
)
from equity.adapters.tx.district_delinquent import DISTRICT_DELINQUENT
from equity.adapters.tx.fort_bend_constable_sales import FortBendConstableSales
from equity.adapters.tx.geo_delinquent import GEO_DELINQUENT
from equity.adapters.tx.harris_clerk_rp import HarrisClerkRealProperty
from equity.adapters.tx.harris_district import HarrisDistrictCivilJudgments
from equity.adapters.tx.harris_district_addresses import HarrisDistrictCivilPartyAddresses
from equity.adapters.tx.harris_district_parties import HarrisDistrictCivilCaseParties
from equity.adapters.tx.harris_jp import HarrisJPCivilJudgments
from equity.adapters.tx.mineral_interests import TarrantMineralInterests
from equity.adapters.tx.oca_reports import all_oca_reports_adapters
from equity.adapters.tx.rrc_p5 import TXRRCOrganizations
from equity.adapters.tx.stratmap import TexasStratMapParcels
from equity.adapters.tx.tarrant_constable_writs import TarrantConstable3Writs
from equity.adapters.tx.tarrant_taxroll import (
    TarrantMineralTaxDelinquent,
    TarrantPersonalPropertyDelinquent,
    TarrantTaxRollDelinquent,
)
from equity.adapters.tx.williamson_jp import WilliamsonJpCivil
from equity.adapters.tx_harris_jp import HarrisJPJudgments
from equity.adapters.tx_travis_delinquent import TravisTaxDelinquent
from equity.adapters.tyler_eagleweb import all_tyler_eagleweb_adapters
from equity.adapters.tyler_research import tyler_research_adapters
from equity.adapters.tyler_selfservice import all_tyler_selfservice_adapters
from equity.adapters.ut.utah_recorder_index import UtahRecorderIndex
from equity.adapters.ut_judgment_documents import UtJudgmentDocuments
from equity.adapters.ut_judgments import UtWeeklyJudgments
from equity.adapters.va_property_cards import property_card_adapters
from equity.adapters.vendor_payments import all_vendor_payment_adapters
from equity.adapters.voter_files import BoulderCountyVoterFile, NorthCarolinaVoterFile
from equity.adapters.vt_probate_calendars import VermontProbateCalendars
from equity.adapters.vt_pttr_archive import VermontTransferArchive
from equity.adapters.wa_digital_archives import wa_digital_archives_adapters
from equity.adapters.wa_judgments import WaSuperiorJudgments
from equity.adapters.wayne_sale_lists import wayne_sale_list_adapters
from equity.adapters.wells import all_well_adapters
from equity.adapters.wi_retr import WisconsinTransferReturns
from equity.adapters.wv.delinquent import WVDelinquentProperties
from equity.adapters.wv.parcelweb import MonongaliaParcelWeb
from equity.adapters.wv.statewide_parcels import WVStatewideParcels
from equity.adapters.wv_delinquent_lands import WvCertifiedLands
from equity.adapters.york_tax_claims import YorkDelinquentTaxes
from equity.adapters.zoning import LocalZoningAdapter, all_zoning_adapters

_ALL: tuple[type[Adapter], ...] = (
    NorthCarolinaVoterFile,  # OhioVoterFile joins once a hand-saved county fixture exists
    BoulderCountyVoterFile,  # one county's free VR-011B file, read by ColoradoVoterFile's layout
    WVStatewideParcels,
    WVDelinquentProperties,
    MonongaliaParcelWeb,
    NDWVDistrictRSS,
    NDWVBankruptcyRSS,
    *all_state_adapters(),
    *all_api_parcel_adapters(),
    *all_csv_parcel_adapters(),
    *all_issg_adapters(),  # Ohio auditors' extracts: home taxes, special assessments
    *all_zoning_adapters(),
    *all_lien_adapters(),
    *all_well_adapters(),
    *all_deed_adapters(),
    *property_card_adapters(),  # Virginia commissioners' property cards: owner lists
    LocalZoningAdapter,
    NJMunicipalCodeLinks,
    ColoradoUCC,
    DCBusiness,
    BaltimoreCitationLiens,
    DouglasTaxLiens,
    MnEcrv,  # Minnesota eCRV public search: every completed sale certificate (deeds)
    TexasStratMapParcels,
    *CAD_ROLLS,  # Dallas, Harris and Travis appraisal district roll exports
    CookCountyParcels,
    IndianaDLGFParcels,
    PolkCountyParcels,
    AcrisRealProperty,
    NycCondoUnits,
    NYCPastDueCharges,
    HonoluluOwners,
    MauiOwners,
    AcrisPersonalProperty,
    PhiladelphiaRTT,
    SusquehannaJournalDeeds,
    IndianaSalesDisclosures,
    NewJerseySR1A,
    NewJerseyModivLenders,
    WisconsinTransferReturns,
    OregonDelinquentTaxpayers,
    ColoradoDelinquentTaxpayers,
    WvCertifiedLands,
    *countysuite_sale_adapters(),
    BerksDeedTransactions,  # Berks County PA recorder's weekly deed reports
    BerksPropertySales,  # Berks County PA assessment office's monthly sales workbooks
    BerksSheriffSaleResults,  # Berks County PA sheriff's sale results
    BerksTaxSaleSold,  # Berks County PA tax claim bureau's sold lists
    ButlerUpsetSale,  # Butler County PA upset tax sale list
    ButlerJudicialSales,  # Butler County PA judicial tax sales and their results
    ButlerRepositoryList,  # Butler County PA tax claim repository list
    ButlerTaxSaleSurplus,  # Butler County PA tax sale excess funds
    CentreUpsetSaleResults,  # Centre County PA upset tax sale results
    YorkDelinquentTaxes,  # York County PA delinquent property tax claims
    FayettePropertyTransfers,  # Fayette County PA recorder's weekly deed transfers
    *wayne_sale_list_adapters(),  # Wayne County PA repository and private tax sale lists
    AlleghenyAssessments,
    ProvidenceTaxRoll,
    HarrisJPJudgments,
    TravisTaxDelinquent,
    *DISTRICT_DELINQUENT,  # delinquent rolls Texas appraisal districts post
    *GEO_DELINQUENT,  # the same, numbered by geographic id (Kerr, Red River)
    DallasTaxRollDelinquent,
    TarrantTaxRollDelinquent,
    TarrantPersonalPropertyDelinquent,
    TarrantMineralInterests,
    TarrantMineralTaxDelinquent,
    DallasMineralTaxDelinquent,
    DentonMineralTaxDelinquent,
    DallasPersonalPropertyDelinquent,
    CollinTaxRollDelinquent,
    CollinPersonalPropertyDelinquent,
    DentonTaxRollDelinquent,
    DentonPersonalPropertyDelinquent,
    HamiltonTNDelinquentTaxes,
    HamiltonTNPersonalPropertyTaxes,
    ArkansasUnsoldTaxParcels,
    AlabamaStateHeldTaxLand,
    VermontTransferArchive,
    NYResidentialAssessmentRatios,
    NYEqualizationRates,
    CTEqualizedGrandList,
    CookUnclaimedPersons,
    CookIndigentCremations,
    CookBurials,
    CookHeightsCrematory,
    HillsboroughOfficialRecords,
    HillsboroughCivilCases,
    HillsboroughCivilFilings,
    HillsboroughGarnishment,
    CitrusCivil,
    HernandoOfficialRecords,
    HernandoCivilFilings,
    AlaskaGeneralCivilFiled,
    PutnamOfficialRecords,
    UtahRecorderIndex,
    FayetteDailyNotebook,
    FayetteRecorderIndex,
    UnionRecorderIndex,
    *all_tyler_selfservice_adapters(),  # county records indexes on Tyler Self-Service
    *all_countysuite_adapters(),  # Pennsylvania prothonotary judgments on CountySuite
    *all_caselook_forms_adapters(),  # Butler County OH Area Courts, on the older CaseLook
    *all_courtview_municipal_adapters(),  # Auglaize County OH Municipal Court
    *all_nv_clark_justice_adapters(),  # Clark County NV justice courts on CourtView
    *all_infocon_adapters(),  # Pennsylvania prothonotary on INFOCON: Lackawanna
    *all_benchmark_courts_adapters(),  # Ohio courts on Benchmark: Columbiana, Warren, Wayne
    *all_caselook_courts_adapters(),  # more Ohio courts on CaseLook
    *all_odyssey_public_access_adapters(),  # court judgments on county Odyssey portals
    *all_oca_reports_adapters(),  # Texas clerks' monthly court activity reports
    *all_countysuite_listing_adapters(),  # the same on CountySuite's older ASP.NET search
    *all_ctrack_judgment_adapters(),  # Pennsylvania prothonotary judgments on C-Track
    *all_caselook_adapters(),  # Ohio certificates of judgment on CaseLook
    *all_courtview_adapters(),  # Ohio certificates of judgment on CourtView eServices
    CarbonJournalMortgages,  # Carbon County PA: mortgages printed in its journal
    WayneRecordings,  # Wayne County PA: mortgages and deeds printed in its journal
    WayneJournal,  # Wayne County PA: its journal's judgment docket and civil actions
    *all_legal_journal_adapters(),  # Pennsylvania judgments printed in county legal journals
    DavidsonCircuit,  # Nashville Circuit Court judgments on the clerk's free CaseSearch
    *all_psi_adapters(),  # Pennsylvania prothonotary judgments on the PSI viewer
    *all_tyler_eagleweb_adapters(),  # Pennsylvania recorder indexes on Tyler EagleWeb
    *landmarkweb_adapters(),  # LandmarkWeb recorder searches, one per county config
    # Vendor-platform recorder indexes: one config per county in config/recorders/
    *browserview_adapters(),  # NewVision BrowserView (Erie County Clerk, NY)
    *recorderworks_adapters(),  # RecorderWorks (San Mateo and Orange, CA)
    *nebraska_deeds_online_adapters(),  # Nebraska Deeds Online (MIPS), 61 NE counties
    *cds_public_inquiry_adapters(),  # Creative Data Solutions Public Inquiry clerks (FL)
    *bis_lookup_adapters(),  # BIS "The Lookup" registers of deeds (NC)
    *edoctec_records_adapters(),  # eDocTec PublicRecords county clerks (TX)
    *volusia_or_adapters(),  # Volusia County clerk Official Records (FL)
    *dts_paxworld_adapters(),  # DTS PAXWorld recorders (OH)
    *cott_esearch_adapters(),  # Cott eSearch clerks (SC)
    *duprocess_adapters(),  # DuProcess Web Inquiry chancery clerks (MS)
    *eagleweb_adapters(),  # Tyler EagleWeb recorders, guest sessions (WA, CO, MT, NM, UT, WY, CA)
    *clatsop_records_adapters(),  # Clatsop County OR recording index (GraphQL)
    *missoula_research_adapters(),  # Missoula County MT Land Research documents (JSON)
    *greenwood_docsearch_adapters(),  # Greenwood County SC Register of Deeds (JSON)
    *nc_nwpub_adapters(),  # Surry County NC Register of Deeds (XML search service)
    *eagleweb_filing_adapters(),  # Tyler EagleWeb, amounts and cited numbers in the list (NE)
    *helion_drr_adapters(),  # Helion Digital Research Room recorders (OR, NV, WA)
    *thecountyrecorder_adapters(),  # theCountyRecorder.com recorders (AZ)
    *cogov_index_adapters(),  # cogov.net county clerk (Canadian OK)
    *clerktrack_adapters(),  # ClerkTrack Web county clerks (NM)
    *edoctec_webforms_adapters(),  # eDocTec WebForms county clerk (Fayette TX)
    *eagleweb_guest_adapters(),  # Tyler EagleWeb public login (Garfield CO, Washington UT)
    *eagleweb_list_adapters(),  # Tyler EagleWeb result lists (Lubbock and Tom Green TX)
    *computer_arts_adapters(),  # Computer Arts Recorded Documents recorders (ID)
    *bis_namepick_adapters(),  # BIS name-pick register of deeds (Forsyth NC)
    *mtcounty_webx_adapters(),  # mtcounty.com Document Search recorders (MT)
    *ccs_asp_adapters(),  # Courthouse Computer Systems ASP land index (no county configured)
    *bristol_north_adapters(),  # Northern Bristol MA Registry of Deeds (Taunton)
    *bis_davidson_adapters(),  # BIS The Lookup, Tennessee form (Shelby TN), Kentucky (Henderson)
    *eagleweb_liber_adapters(),  # Tyler EagleWeb, Michigan liber/page rows (Muskegon MI)
    *elite_tax_sale_adapters(),  # PA tax sale results (Elite Revenue Solutions)
    *burlington_press_adapters(),  # Burlington NJ County Clerk PRESS
    *dutchess_clerk_adapters(),  # Dutchess NY County Clerk Document Search
    *westchester_land_adapters(),  # Westchester NY land records index
    *ims_probate_adapters(),  # DeKalb AL Judge of Probate records (IMS)
    *tyler_research_adapters(),  # Dougherty GA superior court clerk (Tyler RE Search)
    *laserfiche_weblink_adapters(),  # Laserfiche WebLink recorder template (Cowlitz WA)
    *wa_digital_archives_adapters(),  # WA State Archives land records (year-dated)
    *compiled_idx_adapters(),  # Compiled Technologies IDX Search, OH and WV county clerks
    # AcclaimWeb county indexes, one per config/recorders/*.yaml with platform: acclaim
    *all_acclaim_adapters(dedicated=[HamiltonRecorderIndex]),
    *FL_DOR_ROLLS,  # Florida DOR NAL / SDF / NAP county roll files
    FJCCivilJudgments,
    FJCDirectCivilJudgments,
    CourtListenerDockets,
    CourtListenerBankruptcyDockets,
    CourtListenerJudgmentRegistrations,
    EPAJudicialCases,
    EPAAdministrativeOrders,
    HudFhaReo,
    FederalRegisterRealty,
    FederalRegisterLoanSales,
    FhfaHpiZip5,
    FhfaHpiTract,
    OvertureBuildings,
    FemaNfhl,
    CensusAcs5,
    HudFmr,
    HudSafmr,
    LscEvictions,
    HmdaLar,
    TigerTracts,
    TigerTracts2010,
    TractRelationship2020,
    Qoz2018,
    Qoz2027,
    EpaNplSites,
    EpaNplBoundaries,
    EpaCimcBrownfields,
    EchoFacilities,
    FwsNwi,
    SBAChargeOffs,
    SBAPPPChargeOffs,
    SBAPPPLoans,
    SBA7a504Loans,
    USASpendingRecipients,
    IRSExemptOrgs,
    IRS990Officers,
    IRSPtinHolders,
    DOLForm5500,
    EPAFacilityOwners,
    TXRRCOrganizations,
    SECFormD,
    SECInsiders,  # USPTO adapters (federal/uspto.py) join once a recorded fixture exists
    SECInvestmentAdvisers,
    CMSNPPES,
    CMSOpenPayments,
    FMCSACarrierCensus,  # ATFFirearmsLicensees joins once a hand-saved fixture exists
    FMCSALicensingInsurance,
    DOLWageHourCases,  # reads saved files (the DOL API needs a key); DOLOSHAPenalties too, once
    HHSOIGExclusions,
    SECSubmissions,
    OFACSDN,
    OFACConsolidated,
    FDICInstitutions,
    FDICLocations,
    NCUACreditUnions,
    MSHAMines,
    MSHAAssessedPenalties,
    LDARegistrants,
    LDAClients,
    LDALobbyists,
    CMSOptOutAffidavits,
    CMSRevokedProviders,
    FDADrugEstablishments,
    EIA860,
    OsmSubstations,  # OpenStreetMap power=substation, PJM states (ODbL)
    PJMInterconnectionQueue,  # PJM queue export, saved by hand
    *FCC_ULS_ADAPTERS,  # FAAAircraftRegistry joins once a hand-saved fixture exists
    PrinceGeorgesProperty,
    NYNameHistory,
    ColoradoCharityPeople,
    ColoradoNameChanges,
    ConnecticutNameChanges,
    HarrisJPCivilJudgments,
    HarrisClerkRealProperty,
    HarrisDistrictCivilJudgments,
    WaSuperiorJudgments,  # Washington superior courts, statewide Judgment Search
    UtWeeklyJudgments,  # Utah district courts, weekly Judgments Report
    UtJudgmentDocuments,  # Utah: signed district court judgments, daily zips of PDFs
    RichmondCivilJudgments,  # Augusta-Richmond County GA Superior and State Court dockets
    WilliamsonJpCivil,  # Williamson County TX justice courts (Odyssey Public Access)
    HarrisDistrictCivilCaseParties,
    HarrisDistrictCivilPartyAddresses,
    HamiltonJudgmentDockets,
    WestchesterJudgments,
    WestchesterPendency,  # notices of pendency (foreclosures), the same site
    GeorgiaMagistrateJudgments,
    ColumbiaCourtJudgments,
    DoughertyMagistrateJudgments,
    OconeeMagistrateJudgments,
    ClaytonCourtJudgments,
    # Sheriff / constable sales under a writ of execution (court judgments being enforced)
    DuvalSheriffWritSales,
    PalmBeachSheriffWritSales,
    TarrantConstable3Writs,
    FortBendConstableSales,
    PolkSheriffWrits,
    # Court calendars: Vermont probate estate hearings (a rolling window, snapshotted daily)
    VermontProbateCalendars,
    *all_registry_adapters(),
    *all_license_adapters(),
    *all_person_list_adapters(),
    *all_vendor_payment_adapters(),
    # NDWV keeps its original source ids; config/courts.yaml adds every other court.
    *[c for c in court_adapters() if c.court_id not in ("wvnd", "wvnb")],
)
for _cls in _ALL:
    if _cls not in REGISTRY:
        register(_cls)


def by_source_id(source_id: str) -> type[Adapter]:
    for cls in REGISTRY:
        if cls.source_id == source_id:
            return cls
    raise KeyError(source_id)
