# Open data standards, vocabularies and ontologies for a US land and court records graph (equity), as of December 2026

Scope note: the "equity" schema here means its SQL classes (party, entity, business, parcel, instrument, court_case, judgment, address) and edges (entity_link, business_role, ownership_period, owner_snapshot, instrument_party, instrument_parcel, instrument_ref, case_party, judgment lien filings, clock events, claim holders, tax events). Repo facts below come from the repo itself (`config/doc_types.yaml`, `config/debt_kinds.yaml`, `src/equity/ftm.py`). The owner's rule that only objective facts and precisely defined classifications are stored comes from the user's memory note "objective-data-layers" (2026-12-01). The standards were checked on the web on 2026-12-14. Where a claim cites a canonical page that was not fetched in this session, it says so.

## Q1. Real estate standards: what each defines, its cost, its fit to the schema, and the effort to adopt

### Takeaway
Two of these are free and cheap to adopt. The RESO UPI is an IANA-registered URN built from the same FIPS + parcel number the parcel_uid already uses, so it can be added as a computed alias. PRIA's recordable-document-type enumeration and its smaller enums (alias types, parcel-identifier types, vesting types) come under a royalty-free license that allows derivatives with attribution, so they can be crosswalk columns. PRIA cannot replace `doc_types.yaml`: it has no lis pendens, mechanics lien or HOA lien code. LADM (ISO 19152) fits the RRR + bitemporal model best but is a paid ISO text: use it as a conceptual check, not a remodel. MISMO needs a license (fees for non-members), so keep it out of a public repo. The free address standards (FGDC-STD-016, NENA CLDXF-US 2024, NAD schema, USPS Pub 28) are the right source for address component names and suffix tables.

### Cited Findings

**RESO Universal Property Identifier (UPI)**
- The UPI is registered with IANA as the URN form `urn:reso:upi:{upi}`. IANA's example is `urn:reso:upi:us-06037-n-abracanet-r-n`. — [IANA URN registration (reso)](https://www.iana.org/assignments/urn-formal/reso)
- The UPI encodes country, state (FIPS), county (FIPS), subcounty (FIPS), parcel number, property type and an optional sub-property type. RESO says the current version is 2.0, "a new, URN-based model for universal uniqueness". — [RESO UPI page](https://www.reso.org/universal-property-identifier/)
- The US model uses ANSI/FIPS codes for state and county and the APN as the local parcel number. — [RESO 2018 UPI workgroup slides](https://www.reso.org/wp-content/uploads/2018/05/RESO-2018-Spring-MarkBessett-UPI.pdf)
- RESO says the UPI is used in the US and Canada. — [RESO unique identifiers FAQ](https://reso.org/knowledge-base/unique-identifiers-faq)

**RESO Data Dictionary (DD)**
- DD 2.1 documentation is labeled "DRAFT" and lists 44 resources and 2,168 fields. — [dd.reso.org DD 2.1](https://dd.reso.org/DD2.1/). A vendor article titled "RESO Data Dictionary 2.1 is here" suggests it has been released. — [Cotality](https://www.cotality.com/resources/reso-data-dictionary-2-1-is-here-what-it-means-for-mlss-still-running-on-dd-1-7). The two sources conflict on 2.1's status.
- Downloading RESO specifications means agreeing to RESO's End User License Agreement (EULA). — [RESO specs/downloads](https://www.reso.org/specs/)
- A secondary aggregator says the specifications are free and anonymous to access and that membership is needed only for certification. — [api-evangelist/reso (GitHub)](https://github.com/api-evangelist/reso). This was not confirmed against the EULA text.

**MISMO (Mortgage Industry Standards Maintenance Organization)**
- Any organization that downloads MISMO standards or builds technology on them must hold a license. License types are Read Only, Internal Use Only, Non-Commercial Distributor and Commercial Distributor. — [MISMO licenses](https://www.mismo.org/standards-resources/additional-tools-and-resources/about-mismo-licenses); [MISMO license FAQs](https://mismo.org/standards-resources/additional-tools-and-resources/about-mismo-licenses/mismo-license-faqs)
- Members get a license as a member benefit at an annual cost of $3,500. — [MISMO licenses](https://www.mismo.org/standards-resources/additional-tools-and-resources/about-mismo-licenses)
- In 2018 an end-user license for non-members cost $1,500 a year, and downloading could be free when the standards are not used to build new technology. These are 2018 figures. — [National Mortgage Professional, 2018](https://nationalmortgageprofessional.com/news/64979/mismo-announces-licenses-standards-collateral)
- For v3.6.1, non-members can access the reference model, XML Schema, Logical Data Dictionary and release notes. The v3.6.3 member version sits in MISMO Connect. — [MISMO 3.6.1](https://www.mismo.org/standards-resources/mismo-product/mismo-version-3.6.1-reference-model); [MISMO 3.6.3](https://www.mismo.org/standards-resources/mismo-product/mismo-version-3.6.3-reference-model)
- PRIA's v2.4.1 document schema includes `MISMO_SIGNATURE_Type.xsd`, so PRIA reuses MISMO components. — [PRIA_DOCUMENT v2.4.1 schema (MN legislature copy)](https://www.commissions.leg.state.mn.us/inactive/erer/report/PRIA_DOCUMENT_v2_4_1.pdf)

**PRIA (Property Records Industry Association) eRecording XML and document types**
- PRIA License v1.1 (Nov 2003) is in the schema text. It grants a "worldwide, royalty-free, irrevocable, perpetual, non-exclusive license" to reproduce the work, prepare derivative works and distribute them. Conditions: reproduce the copyright notice and license text verbatim, include a notice in software, and inform PRIA of any published derivative and send it a copy. — [PRIA_DOCUMENT v2.4.1 schema](https://www.commissions.leg.state.mn.us/inactive/erer/report/PRIA_DOCUMENT_v2_4_1.pdf)
- `PRIA_RecordableDocumentTypeEnumerated` (v2.4.1) has 31 values: AbstractOfJudgment, AffadavitOfDeath [sic], Assignment, AssignmentOfMortgage, AssignmentOfDeedOfTrust, BargainAndSaleDeed, BlanketAssignment, Deed, DeedOfTrust, FederalTaxLien, Judgment, ModificationAgreementOrConsolidationAgreement, Mortgage, Other, PartialSatisfactionOfLien, PowerOfAttorney, QuitClaimDeed, Reconveyance, ReleaseOfLien, ReleaseOfFederalTaxLien, ReleaseOfStateTaxLien, ReleaseOfTreasurersTaxLien, SatisfactionOfLien, SatisfactionOfMortgage, SecurityInstrument, SignatureAffidavit, StateTaxLien, SubordinateLienAgreement, SubstitutionOfTrustee, TreasurersTaxLien, WarrantyDeed. Types use `_TypeOtherDescription` when "Other" is chosen. — [PRIA_DOCUMENT v2.4.1 schema](https://www.commissions.leg.state.mn.us/inactive/erer/report/PRIA_DOCUMENT_v2_4_1.pdf) (values extracted from the XSD text in this session)
- The same schema has other enumerations that fit the equity schema:
  - name alias types: FormerlyKnownAs, NowKnownAs, AlsoKnownAs
  - marital status: Married, Unmarried, Divorced, Separated, NotProvided, Unknown
  - vesting/tenancy: FeeSimple, JointTenants, TenantsInCommon, CommunityProperty, Leasehold, Other
  - parcel identifier types: ParcelIdentificationNumber, TaxMapIdentifier, TaxParcelIdentifier, AssessorUnformattedIdentifier, TorrensCertificateIdentifier
  - legal description types: LongLegal, ShortLegal, MetesAndBounds
  - platted and unplatted land types: Subdivision, Condominium, Timeshare; GovernmentSurvey, LandGrant, NativeAmericanLandIdentifier, RancheroIdentifier, TownshipIdentifier
  - non-person entity types: Corporation, JointVenture, LimitedLiabilityCompany, LimitedPartnership, NonProfitCorporation, Partnership, SoleProprietorship, Trust
  - consideration types: SalePrice, Judgment, Lien, AttorneysFee
  
  — [PRIA_DOCUMENT v2.4.1 schema](https://www.commissions.leg.state.mn.us/inactive/erer/report/PRIA_DOCUMENT_v2_4_1.pdf)
- PRIA's current XML work centers on v2.4.2. A 2025 PRIA eCertification draft builds on the "standard PRIA v. 2.4.2 XML request and response". — [PRIA eCertification draft, 2025](https://pria.us/wp-content/uploads/eCertification-Master-Doc_STYLE_07_02_2025_STYLE_REVIEW_CLEAN-2.pdf)
- California's CeRTNA eRecording platform publishes 33 PRIA_DOCUMENT codes. These include PRIA codes plus local ones (NoticeOfDefault, NoticeOfTrusteeSale, TrusteeDeed, NoticeOfCompletion, OilAndGasLeases, SubstitutionOfTrusteeAndFullReconveyance, DeedOfTrustWithAssignmentOfRents, PCOR, TransferDeclaration). It says counties vary in which types they accept. — [CeRTNA ERDS document types](https://www.certnaca.gov/erds-document-types)
- Georgia's GSCCCA says most of its instrument types map directly to an enumerated PRIA type, with a few marked extensions. — [GSCCCA eFiling instrument types](https://efile.gsccca.org/downloads/RE_PortalInstrumentTypes.pdf)

**OSCRE Industry Data Model**
- The IDM is free to access and use after registration under an end-user license. Commercial users (software firms, consultants, service providers) need a Commercial Use License Agreement. The licensing page also mentions a Creative Commons license for the standards. — [OSCRE Introducing the Data Model](https://www.oscre.org/Industry-Data-Model/Introducing-the-Data-Model); [OSCRE licensing](https://www.oscre.org/New-Website-Design/Licensing-to-Fit-Your-Needs)
- In August 2025 OSCRE announced a strategic shift and "significant enhancements" to the IDM. — [FMLink, OSCRE 2025-26 board](https://www.fmlink.com/oscre-announces-2025-26-board-of-directors-to-lead-development-of-real-estate-data-standards/)

**ISO 19152 LADM (Land Administration Domain Model), Edition II**
- ISO 19152-1:2024 (generic conceptual model) was published in early 2024. — [FIG news, Feb 2024](https://fig.net/news/news_2024/02_ISO-ladm-II.asp)
- ISO 19152-2:2025 (land registration) was published 29 May 2025 and replaces ISO 19152:2012. — [ISO 19152-2](https://www.iso.org/standard/81264.html); [BSI Knowledge](https://knowledge.bsigroup.com/products/geographic-information-land-administration-domain-model-ladm-part-2-land-registration)
- A FIG 2025 paper says the first five parts of Edition II are published as ISO standards: Part 3 marine georegulation (2024), Part 4 valuation information, Part 5 spatial plan information. — [FIG 2025 paper, Kara, van Oosterom et al.](https://fig.net/resources/proceedings/fig_proceedings/fig2025/papers/ts08a/TS08A_kara_van_oosterom_et_al_13116.pdf); [GIM International](https://www.gim-international.com/content/news/a-new-global-benchmark-for-land-administration)
- Australia and Norway sell national adoptions (AS/NZS ISO 19152-2:2025; ISO 19152-2:2025 at standard.no), which confirms it is a paid standard. — [Standards Australia](https://store.standards.org.au/product/as-nzs-iso-19152-2-2025); [Standard Norge](https://online.standard.no/en/iso-19152-2-2025)

**FGDC Cadastral Data Content Standard**
- The latest version found is 1.4 ("Fourth Revision", May 2008). FGDC-STD-014.1 (Framework Part 1: Cadastral) is a profile of it. — [FGDC Cadastral Data Content Standard v1.4](https://fgdc.gov/standards/fgdc-endorsed-external-standards/projects/cadastral/cadastral-data-standard-v1-4.pdf)
- The Cadastral NSDI defines a minimum set of parcel attributes and the reference frameworks (PLSS, subdivisions). — [FGDC Cadastral NSDI reference document](https://www.fgdc.gov/standards/projects/cadastral/cadastral-nsdi-reference-document.pdf); [BLM PLSS CadNSDI handbook](https://ftpgeoinfo.msl.mt.gov/Documents/MSDI/Cadastral/PLSS/PublicationHandbookOct2016.pdf)

**Address standards**
- FGDC-STD-016-2011, the United States Thoroughfare, Landmark, and Postal Address Data Standard, was endorsed in February 2011. Its XML schemas are published at fgdc.gov. — [FGDC address standard](https://fgdc.gov/standards/projects/address-data)
- The National Address Database (NAD, US DOT) used a 2017 schema loosely based on NENA NG9-1-1 and the FGDC address standard. It has moved to a new schema aligned to FGDC Address Subcommittee content requirements. The 2023 schema is a single flat table based largely on NENA CLDXF. — [DOT NAD](https://www.transportation.gov/gis/national-address-database); [NAD Schema 2023-04](https://www.transportation.gov/sites/dot.gov/files/2023-07/NAD_Schema_202304.pdf)
- data.gov lists an NAD FGDB template modified April 2026. — [data.gov NAD template](https://catalog.data.gov/dataset/national-address-database-nad-fgdb-template)
- NENA CLDXF-US (Civic Location Data Exchange Format) is a US profile of PIDF-LO. The current text is NENA-STA-004.2-2024. NENA-REF-007.1-2024 covers converting between the FGDC standard and CLDXF-US. CLDXF uses USPS Publication 28 Appendix B for state abbreviations. — [NENA KB: CLDXF-US](https://kb.nena.org/wiki/CLDXF_(Civic_Location_Data_Exchange_Format))
- USPS Publication 28 (Postal Addressing Standards) is a free USPS web publication. Its appendices give state abbreviations, street suffixes and secondary unit designators. — [USPS Pub 28](https://pe.usps.com/text/pub28/welcome.htm) (canonical page, not fetched this session; Appendix B use confirmed via [NENA KB](https://kb.nena.org/wiki/CLDXF_(Civic_Location_Data_Exchange_Format)))

### Inferences
- **UPI vs parcel_uid.** The UPI is a superset of equity's id: country + state FIPS + county FIPS + subcounty + parcel number + property type + sub-property. Equity can emit `upi` as a computed column, e.g. `urn:reso:upi:us-{SSCCC}-n-{parcel}-r-n`, without remodeling. The catch is that the UPI's parcel-number normalization rules may differ from equity's normalized local id. Keep parcel_uid as the key and store the UPI as an alias. Effort: one function plus tests. Payoff: a join key that MLS/proptech data will recognize.
- **PRIA vs doc_types.yaml.** PRIA's list covers most of equity's `lien_doc_types`:
  - DEED_OF_TRUST → DeedOfTrust
  - MORTGAGE → Mortgage
  - ABSTRACT_OF_JUDGMENT → AbstractOfJudgment
  - JUDGMENT_LIEN → Judgment
  - TAX_LIEN_STATE → StateTaxLien
  - TAX_LIEN_FEDERAL → FederalTaxLien
  - release refs → ReleaseOfLien / SatisfactionOfMortgage / Reconveyance / PartialSatisfactionOfLien
  - assignments → AssignmentOf*
  - modify refs → ModificationAgreementOrConsolidationAgreement
  
  It has no code for LIS_PENDENS, MECHANICS_LIEN, HOA_LIEN or STATUTORY_LIEN. Those become `Other` + description, or a CeRTNA/GSCCCA extension. So: keep equity's codes as primary and add a `pria_code` crosswalk column. Do not replace them. The license allows this with an attribution notice and a notice to PRIA.
- **Other PRIA enums worth reusing as-is:**
  - AKA/FKA/NKA as a party-name relation type. This fits "party = name as printed, never merged".
  - Vesting types (JointTenants, TenantsInCommon, CommunityProperty) as an objective attribute of ownership_period.
  - Parcel-identifier types (TaxParcelIdentifier vs TorrensCertificateIdentifier) as an id-kind column.
- **LADM fit.** This comes from the 2012 edition's well-known classes; it was not checked against the 2024/2025 text in this session.
  - LA_Party → party/entity
  - LA_RRR (Right / Restriction / Responsibility, with mortgage modeled as a restriction that carries a ranking) → ownership_period, liens and lien priority
  - LA_BAUnit / LA_SpatialUnit → parcel
  - LA_AdministrativeSource → instrument
  - VersionedObject lifespan → transaction time
  
  This is the closest conceptual match to equity's model, and the vocabulary could serve as documentation and a crosswalk in `docs/`. A full remodel buys nothing for a DuckDB graph, and the ISO text costs money.
- **MISMO.** It is optimized for loan origination and servicing messages, and redistributing enum names in a public repo may need a license. Low priority unless equity ingests MISMO-formatted servicing data.
- **OSCRE.** It targets commercial asset, lease and portfolio management, not recorded title or liens. It is not relevant.
- **FGDC Cadastral v1.4 (2008).** It is old but free. It is useful only as a definitions reference for parcel attributes and PLSS. It adds nothing that parcel_uid lacks.
- **Address.** Name equity's address component columns after FGDC-STD-016 / NENA CLDXF-US elements (the NAD uses these), and drive `street_norm` from Pub 28's suffix and unit tables. All free. Effort: a vocabulary/crosswalk, no remodel.

### Gaps
- The normative UPI 2.0 rules for parcel-number normalization, subcounty and property-type codes were not retrieved (upi.reso.org has examples).
- The RESO EULA text was not read. Whether a public repo may redistribute DD field names or the UPI spec is unconfirmed.
- The PRIA v2.4.2 enumeration (vs the v2.4.1 values above) and the pria.us download terms for v2.4.2 were not retrieved. The license text above is from the v2.4.1 file.
- The current MISMO non-member fee (beyond the 2018 figure) was not found.
- The LADM 2024/2025 class names and attributes were not verified, because the standard is paywalled. Exact publication dates for Parts 4 and 5 were not confirmed.
- No FGDC Cadastral version after 1.4 was found.

## Q2. Legal and court standards: NIEM, ECF, the NCSC Guide, SALI, Akoma Ntoso, LKIF, ELI/ECLI, courts-db, IACA UCC

### Takeaway
The NCSC/COSCA State Court Guide to Statistical Reporting (v2.2.2, Jan 2023) is the one free, nationally used code list for civil case types and manners of disposition that a court_case table can adopt. It includes "Seller Plaintiff (Debt Collection)", "Mortgage Foreclosure" and "Landlord/Tenant–Unlawful Detainer", and its reporting XML is NIEM-based. It has no code list of judgment *kinds*: disposition is coded by manner (jury, bench, non-trial, with default and summary judgment named inside non-trial). NIEM 6.0 and ECF 5.01 are free exchange-format standards, but ECF leaves case-type values to court-specific code lists, so neither gives a national enum. Free Law Project's courts-db is the best free court-id crosswalk. IACA's UCC XML (v4.0, modified per state) matters only for UCC/fixture filings. SALI LMSS, Akoma Ntoso, LKIF and ELI/ECLI add little to a records graph.

### Cited Findings

**NCSC / COSCA State Court Guide to Statistical Reporting**
- Version 2.2.2, updated January 5, 2023. It is a joint project of the Conference of State Court Administrators and the National Center for State Courts. — [State Court Guide v2.2.2 (copy on courtswv.gov)](https://www.courtswv.gov/sites/default/pubfilesmnt/2023-10/State-Court-Guide-to-Statistical-Reporting.pdf)
- Trial court case types fall in five categories: Civil, Domestic Relations, Criminal, Juvenile, Traffic/Parking/Ordinance. Data is in three sections: Status Category (pending, incoming, outgoing), Case Characteristic, and Manner of Disposition. Courts report to the Court Statistics Project as a NIEM-compliant XML document defined in the Court Statistics IEPD. — [State Court Guide v2.2.2](https://www.courtswv.gov/sites/default/pubfilesmnt/2023-10/State-Court-Guide-to-Statistical-Reporting.pdf)
- Civil case types defined in the Guide (extracted from the PDF text this session):
  - Tort: Automobile Tort, Intentional Tort, Malpractice–Medical, Malpractice–Other, Premises Liability, Product Liability, Slander/Libel/Defamation, Tort–Other
  - Contract: Buyer Plaintiff, Employment Dispute–Discrimination, Employment Dispute–Other, Fraud, Landlord/Tenant Dispute–Unlawful Detainer, Landlord/Tenant Dispute–Other, Mortgage Foreclosure, Seller Plaintiff (Debt Collection), Contract–Other
  - Real property: Eminent Domain, Real Property–Other
  - Small Claims
  - Probate: Probate/Wills/Intestate, Guardianship–Adult/Juvenile/Unknown, Conservatorship/Trusteeship, Probate/Estate–Other
  - Appeals: Appeal from Administrative Agency, Civil Appeals–Other
  - Habeas Corpus, Writ, Mental Health, Tax, Civil–Other
  
  — [State Court Guide v2.2.2](https://www.courtswv.gov/sites/default/pubfilesmnt/2023-10/State-Court-Guide-to-Statistical-Reporting.pdf)
- Manner of disposition is Jury Trial, Bench/Non-Jury Trial, or Non-Trial Disposition. The Guide lists summary judgment, settlement, ADR, default judgment, dismissal, transfer to another court, bindover, guilty plea/stipulation and nolle prosequi as non-trial dispositions. Status categories include New Filing, Reopened, Reactivated and Entry of Judgment; a reopened case is one where a judgment was entered and later reopened. — [State Court Guide v2.2.2](https://www.courtswv.gov/sites/default/pubfilesmnt/2023-10/State-Court-Guide-to-Statistical-Reporting.pdf)
- The Guide warns that its categories are defined for statistical reporting and may differ from a particular state's usage. — [State Court Guide v2.2.2](https://www.courtswv.gov/sites/default/pubfilesmnt/2023-10/State-Court-Guide-to-Statistical-Reporting.pdf)

**NIEM (National Information Exchange Model) 6.0, Justice domain**
- NIEM Model 6.0 is an OASIS Standard dated 28 November 2025 (NIEMOpen, an OASIS Open Project). The Naming and Design Rules 6.0 are dated 5 December 2025. — [NIEM Model v6.0 OS](https://docs.oasis-open.org/niemopen/niem-model/v6.0/os/niem-model-v6.0-os.pdf); [NIEM NDR v6.0](https://docs.oasis-open.org/niemopen/ndr/v6.0/niem-ndr-v6.0.pdf)
- The 6.0 release brought namespace URI changes from the move to OASIS, code-set updates, and a Justice domain aligned to the rest of the model ("Justice 6.0"). — [NIEM 6.0 release notes](https://niem.github.io/niem-releases/6.0)
- The Justice domain descends from the Global Justice XML Data Model. BJA (DOJ Office of Justice Programs) is its data steward. — [BJA FAQ](https://www.bja.ojp.gov/frequently-asked-questions?page=16)

**OASIS LegalXML Electronic Court Filing (ECF)**
- ECF 5.01 Committee Specification 01 is dated 29 September 2023. It represents code lists in OASIS Genericode, separates normative code lists from court-specific ones (§5.2.2), and has an appendix of example case-type augmentations. — [ECF 5.01](https://docs.oasis-open.org/legalxml-courtfiling/ecf/v5.01/ecf-v5.01.html)
- ECF has case-type namespaces such as `civil`. — [ECF 5.01 civil namespace](https://docs.oasis-open.org/legalxml-courtfiling/ns/v5.01/civil)
- The v5.0 change log added Genericode lists for case/filing, document sensitivity and identification category. — [ECF 5.0 change log](https://docs.oasis-open.org/legalxml-courtfiling/ecf/v5.0/csprd03/Change-Log.doc)
- A non-normative JSON representation (ECF JSON 5.0) exists. — [ECF JSON 5.0](https://docs.oasis-open.org/legalxml-courtfiling/ecf-json/v5.0/ecf-json-v5.0.html)

**SALI LMSS (Legal Matter Standard Specification)**
- The specification and documentation are licensed CC BY-ND, chosen to "preserve canonical reference versions". The XML implementation on GitHub is MIT. — [SALI: Using the LMSS](https://sali.org/Using-the-LMSS)
- LMSS.owl provides over 18,000 tags. FOLIO (ALEA Institute), a separate project derived from LMSS, publishes its data under CC BY 4.0. — [FOLIO project listing](https://awesome.ecosyste.ms/projects/github.com%2Falea-institute%2Ffolio)

**Free Law Project courts-db**
- courts-db is a Python library / JSON file with structured data on "nearly every American court, past or present". It has 718 court identifiers and 2,100+ regexes for mapping court-name strings to ids, with 99.998% reported parsing accuracy on about 16M strings. — [Free Law Project: courts-db](https://free.law/projects/courts-db/); [launch post](https://free.law/2020/03/10/courts-db-a-new-open-database/)
- Fields include `system` (state/federal) and `level` (COLR, IAC, GJC, LJC). Example id: `mass` (Massachusetts SJC). `find_court()` maps a name string to ids. — [PyPI courts-db](https://pypi.org/project/courts-db/); [GitHub](https://www.github.com/freelawproject/courts-db)

**IACA UCC XML**
- Indiana's implementation guide cites "XML Technical Specifications for UCC Filings v4.0". — [Indiana UCC XML guide](https://inbiz.in.gov:443/Assets/IndianaUCCXML_ImplementationGuide.pdf)
- Georgia (GSCCCA) uses a modified IACA File XML schema. — [GSCCCA UCC File XML Guide](https://efile.gsccca.org/downloads/UCC-API-downloads/GSCCCA_UCC_File_XML_Guide.pdf)
- Louisiana publishes its own XSD that differs from the IACA standard. — [Louisiana UCC Bulk API Guide](https://static.sos.la.gov/UCC/UCC_Bulk_API_Guide.pdf)
- Illinois administrative code adopts the IACA XML format, validated against a DTD. — [Ill. Admin. Code 14 §180.19](https://ilga.gov/commission/jcar/admincode/014/014001800000190R.html)

**Akoma Ntoso, ELI/ECLI and LKIF (canonical pages, not fetched this session)**
- Akoma Ntoso (OASIS LegalDocML) is an XML vocabulary for the text of legislative and judicial documents. — [OASIS Akoma Ntoso v1.0 vocabulary](https://docs.oasis-open.org/legaldocml/akn-core/v1.0/akn-core-v1.0-part1-vocabulary.html)
- ECLI (European Case Law Identifier) and ELI (European Legislation Identifier) are EU identifier schemes for judgments and legislation. — [e-Justice: ECLI](https://e-justice.europa.eu/topics/legislation-and-case-law/european-case-law-identifier-ecli_en); [EUR-Lex: ELI](https://eur-lex.europa.eu/eli-register/about.html)
- LKIF-Core is an academic OWL ontology of legal concepts from the ESTRELLA project. — [lkif-core on GitHub](https://github.com/RinkeHoekstra/lkif-core)

### Inferences
- **NCSC → court_case.** Add `ncsc_case_type` (e.g. `CIVIL.CONTRACT.SELLER_PLAINTIFF_DEBT_COLLECTION`) and `ncsc_manner_of_disposition` crosswalk columns next to each court's own case-type code. Map from `config/courts*` per court. These are precisely defined, externally published classes, which fits the owner's objective-classification rule (memory note "objective-data-layers"). Effort: a YAML crosswalk per court source. Payoff: one cross-state vocabulary for case type and how a case ended.
- **Judgment fields.** NCSC does not classify judgments (money vs possession, confession, default). Equity's judgment table should keep its own enum, defined in `docs/definitions.md` with statute citations, and record default and summary judgment as NCSC non-trial disposition subtypes.
- **NIEM and ECF.** They are worth knowing as exchange formats (CSP reporting and e-filing feeds use them). They give no ready national enum for case types (ECF leaves them court-specific) or for judgment liens. Adopt neither as a model. Read their element names only when parsing a source that emits them.
- **courts-db.** Map `config/courts.yaml` ids to courts-db ids where they exist. CourtListener uses the same ids, so this links to RECAP/CourtListener data. Keep equity's own court ids for trial and county courts that courts-db lacks.
- **IACA UCC.** Relevant only if equity ingests SOS UCC data, which the `statutory_lien` kind already mentions. Its filing types (initial, amendment, continuation, termination, assignment) map onto instrument + instrument_ref. Its debtor and secured-party roles map onto instrument_party roles. Use as a crosswalk only.
- **SALI LMSS.** It classifies law-firm matters (intake, billing, area of law). It is not a records ontology. CC BY-ND forbids publishing modified versions of the spec, though using the codes is fine. Low value. FOLIO (CC BY 4.0) is the permissive alternative if ever needed.
- **Akoma Ntoso, LKIF, ELI/ECLI.** Not relevant. Equity stores dates and cited statutes, not document text or legal reasoning. ELI/ECLI are European identifier schemes; the US equivalent need is met by courts-db id + normalized case number.

### Gaps
- No national US code list of judgment types or judgment-lien filing types was found in any standard (NCSC, NIEM, ECF).
- Whether NIEM Justice 6.0 has Lien or Judgment elements was not confirmed; the search did not surface them.
- The ECF normative Genericode case-type values were not retrieved.
- The IACA spec's license and current version were not confirmed from iaca.org itself; v4.0 is inferred from a state guide.
- courts-db's license and its coverage of state trial courts (county-level courts of common pleas, district and circuit courts) were not confirmed.

## Q3. Entity, finance, provenance and export standards: LEI/GLEIF, ELF, FIBO, BODS, Popolo, schema.org, Wikidata, PROV-O, SQL:2011, and FtM's gaps

### Takeaway
The GLEIF ELF code list (ISO 20275, v1.6, Feb 2026, CSV/XLSX, free from GLEIF) gives stable 4-character codes for legal forms. It is the code-list counterpart to the FtM "fingerprints" form normalizer and belongs as a crosswalk on business. LEIs and GLEIF Level 2 "who owns whom" data matter only for institutional parties (lenders, servicers, debt buyers, creditors), not for small LLCs or people. BODS 0.4 (May 2024) is a natural second export for business_role/entity_link because it models dated, sourced ownership statements. FIBO (MIT) is a definitions source, not a schema to adopt. PROV-O and SQL:2011's bitemporal model are free vocabularies for equity's provenance and its two clocks. FtM has RealEstate, Ownership, Debt, CourtCase and CourtCaseParty, but no Mortgage, Lien, Judgment or recorded-instrument schema. Debt is a bare debtor→creditor edge with no link to collateral, and RealEstate has only a free-text `encumbrance` and no `parcelNumber`. So FtM export of the lien stack is inherently lossy.

### Cited Findings

**GLEIF ISO 20275 Entity Legal Forms (ELF)**
- The current code list is v1.6, released February 2026 (files dated 2026-02-19), in Excel and CSV, with a change file from v1.5. It covers more than 3,600 legal forms in more than 200 jurisdictions. ISO 20275 was published July 2017. — [GLEIF ELF page](https://www.gleif.org/en/about-lei/iso-20275-entity-legal-forms-code-list)
- Earlier: v1.5 is dated September 2023. — [ELF v1.5 PDF](https://www.gleif.org/lei-data/code-lists/iso-20275-entity-legal-forms-code-list/2023-09-28-elf-code-list-v1.5.pdf)

**GLEIF LEI Level 2 relationship data**
- The Level 2 Relationship Record Golden Copy answers "who owns whom": it gives direct and ultimate parents, only where those parents have LEIs. It holds only current Level 2 information. — [GLEIF Golden Copy download](https://www.gleif.org/en/lei-data/gleif-golden-copy/download-the-golden-copy); [Golden Copy spec v2.2](https://www.gleif.org/lei-data/gleif-golden-copy/2022-02-23_gleif-golden-copy-and-delta-files_v2.2-final.pdf)
- GLEIF's spec says the files are free of charge, subject to the LEI Data Terms of Use. — [Golden Copy spec v2.2](https://www.gleif.org/lei-data/gleif-golden-copy/2022-02-23_gleif-golden-copy-and-delta-files_v2.2-final.pdf)
- Third parties republish GLEIF data under CC0 1.0. — [OpenOwnership BODS GLEIF dataset](https://bods-data.openownership.org/source/gleif_version_0_4/)
- The GLEIF Data Dictionary v1.2 is dated 2025-11-18. — [GLEIF Data Dictionary v1.2](https://www.gleif.org/lei-data/access-and-use-lei-data/gleif-data-dictionary/2025-11-18_gleif-data-dictionary_v1.2_final.pdf)

**FIBO (Financial Industry Business Ontology)**
- FIBO is MIT-licensed, with copyright held by the EDM Council and OMG. — [FIBO LOAN metadata (mirror)](https://huggingface.co/datasets/wikipunk/fibo2023Q3/blob/main/src/LOAN/MetadataLOAN.rdf); [EDM Council FDTA response to FHFA](https://fhfa.gov/sites/default/files/2024-10/34_EDM_Council.pdf)
- 2025 releases moved some FND ontologies into the OMG Commons Ontology Library. The LOAN domain includes collateral. — [FIBO release notes](https://spec.edmcouncil.org/fibo/release-notes); [Open Risk Manual: Loan Collateral](https://www.openriskmanual.org/wiki/Loan_Collateral)

**OpenOwnership Beneficial Ownership Data Standard (BODS) 0.4**
- The changelog dates 0.4 to 8 May 2024. It adds a `recordDetails` object, makes `statementDate` required, renames the "Relationship" statement type, and supports indirect relationships. — [BODS changelog](https://standard.openownership.org/en/main/standard/changelog.html)
- 0.4 also adds tracking of how relationships change over time and separates core data from metadata. Further changes are expected before 1.0. — [OpenOwnership 0.4 launch](https://www.openownership.org/en/blog/an-open-solution-for-interoperability-the-launch-of-version-04-of-the-beneficial-ownership-data-standard/)
- Adoption: BODS is the UK government's official open standard for beneficial ownership. Canada, Nigeria, Latvia, Armenia, Namibia and Botswana have adopted it or are adopting it. — [OpenOwnership 0.4 launch](https://www.openownership.org/en/blog/an-open-solution-for-interoperability-the-launch-of-version-04-of-the-beneficial-ownership-data-standard/); [BODS site](https://standard.openownership.org/)

**FollowTheMoney (FtM)**
- FtM has 71 schemata, including RealEstate, Ownership, Debt, CourtCase, CourtCaseParty, Security, Address, Interest, Occupancy, Representation and Succession. It has no Mortgage, Lien or Judgment schema. The project is MIT-licensed. — [FtM schema explorer](https://followthemoney.tech/explorer/schemata/); [FtM CourtCase](https://followthemoney.tech/explorer/schemata/CourtCase/)
- **RealEstate** (child of Asset): registrationNumber, latitude, longitude, censusBlock, cadastralCode, area, titleNumber, tenure, encumbrance (string), propertyType, landType, createDate ("Record date"), parent, subunits. Inherited: amount/currency and `Thing:courtCase`. It has no `parcelNumber`; cadastralCode is the closest field. — [FtM RealEstate](https://followthemoney.tech/explorer/schemata/RealEstate/)
- **Debt** is an edge (debtor → creditor) inheriting from Interval and Value: amount, currency, date, startDate, endDate, recordId, proof, sourceUrl, publisher. Its page does not mention collateral, mortgage, lien or security. — [FtM Debt](https://followthemoney.tech/explorer/schemata/Debt/)
- **CourtCase:** caseNumber, fileDate, category, type, status, court (string), closeDate, parties. — [FtM CourtCase](https://followthemoney.tech/explorer/schemata/CourtCase/)
- **Ownership** is an edge (owner → asset): percentage, sharesCount/Value/Currency/Type, legalBasis, ownershipType, plus role, status, startDate, endDate, recordId from Interest/Interval. — [FtM Ownership](https://followthemoney.tech/explorer/schemata/Ownership/)
- Equity's `src/equity/ftm.py` already emits Person, Company, LegalEntity, Address, RealEstate, Ownership, Debt, CourtCase, CourtCaseParty and Directorship (repo, checked this session).

**Popolo, schema.org, Wikidata, PROV-O and SQL:2011 (canonical pages, not fetched this session)**
- Popolo is a set of specs for people, organizations, memberships and posts, aimed at legislative and open-government data. — [Popolo specs](https://www.popoloproject.com/specs/)
- schema.org's RealEstateListing describes listing offers, not title or lien records. — [schema.org RealEstateListing](https://schema.org/RealEstateListing)
- Wikidata has identifier properties such as P1278 (Legal Entity Identifier). — [Wikidata P1278](https://www.wikidata.org/wiki/Property:P1278)
- W3C PROV-O (W3C Recommendation, 2013) defines prov:Entity, prov:Activity, prov:Agent, prov:wasDerivedFrom, prov:wasGeneratedBy, prov:generatedAtTime and prov:invalidatedAtTime. — [W3C PROV-O](https://www.w3.org/TR/prov-o/)
- SQL:2011 added application-time period tables (valid time) and system-versioned tables (transaction time); together they make bitemporal tables. — [Kulkarni & Michels, "Temporal features in SQL:2011", SIGMOD Record 2012](https://sigmodrecord.org/publications/sigmodRecords/1209/pdfs/07.industry.kulkarni.pdf)

### Inferences
- **ELF vs FtM fingerprints.** Fingerprints normalize company-name suffixes (e.g. "Limited Liability Company" → "llc") to help string matching. ELF assigns a stable, ISO-maintained code per jurisdiction and legal form. They do different jobs. Add `elf_code` to business, mapped from (state, form) through a small crosswalk built from GLEIF's CSV filtered to US jurisdictions. Keep fingerprints for name normalization. Effort: one CSV and one YAML. Payoff: a precisely defined, externally owned legal-form class.
- **LEI.** Add `lei` as an optional identifier on business/entity for creditors, lenders, servicers and debt buyers that have one. It gives a cross-dataset join to the GLEIF golden copy, including parent chains for bank and servicer groups. Do not expect coverage of debtor LLCs or people.
- **BODS.** BODS statements carry a statementDate, a source and replacement semantics, which mirrors equity's two clocks and provenance. A BODS export of `business_role` / `entity_link` (only links with evidence) would let equity's business data join OpenOwnership and UK Companies House tooling. Effort: an exporter like `ftm.py`. Moderate payoff. It is pre-1.0 and changing.
- **FIBO.** It is OWL-heavy, and a full FIBO import is a remodel with poor fit to county records. Use FIBO class IRIs only as `definition_uri` references in `config/debt_kinds.yaml` and `docs/definitions.md`, where a matching concept exists (loan, collateral, legal person).
- **FtM gaps for real estate.** FtM can say "X owns parcel Y" (Ownership) and "X owes Z" (Debt), but not "this debt is secured by / recorded against parcel Y, ranked N, released by instrument R". The usual workarounds are lossy:
  - put the mortgage in Debt with `proof` → a Document entity for the recorded instrument
  - set `RealEstate:encumbrance` to a text summary
  - use UnknownLink between the Debt or Document and the RealEstate
  
  Options: (a) keep FtM as a summary export and say it is lossy, or (b) propose upstream FtM properties: Debt:collateral → Asset, RealEstate:parcelNumber, and a RecordedInstrument or Lien interval. Either way, equity's SQL schema stays the system of record.
- **PROV-O and SQL:2011.** Name provenance columns and exports after PROV-O terms (`was_derived_from`, `generated_at_time`, `invalidated_at_time`, `was_generated_by` → build run / rule id+version). Name the clocks after SQL:2011 terms: half-open `[valid_from, valid_to)` for application time and `[sys_from, sys_to)` for system time. This costs a convention document plus a few renames or views. No remodel is needed even if DuckDB lacks native `FOR SYSTEM_TIME AS OF` syntax (a view macro can supply it).
- **Popolo, schema.org.** No gain for a records graph. Popolo is for politicians and posts. schema.org is a publishing vocabulary (JSON-LD for web pages) and could be used only if equity publishes public pages, which it must not do for private persons.
- **Wikidata.** Useful only to attach external ids to institutions and places: LEI (P1278), plus county FIPS and OpenCorporates ids if those properties are confirmed. It is not a vocabulary to model against.

### Gaps
- GLEIF's own current license statement for the ELF list and the Level 2 files was not seen. CC0 is asserted only by third parties; GLEIF says "free of charge" under its Terms of Use.
- How ELF v1.6 covers US entities (per-state codes vs national codes) was not confirmed.
- Whether FIBO has a dedicated Lien class was not confirmed.
- The BODS 0.4 field names for replacement/versioning were not checked against the schema.
- Wikidata property numbers other than P1278 (county FIPS, OpenCorporates) were not verified this session.
- DuckDB's support for SQL:2011 temporal syntax was not verified.
- PROV-O, Popolo, schema.org, Akoma Ntoso, ELI/ECLI and LKIF facts come from canonical pages that were not fetched this session.

## Q4. Which are free and light enough that adopting their code lists gives most of the benefit without remodeling? Ranked "adopt first" list

### Takeaway
Most of the gain in rigor and interoperability comes from crosswalk columns and identifier aliases built from free code lists. None of these needs a model, and none changes equity's classes. In order:
1. RESO UPI alias on parcel
2. PRIA document-type, alias and vesting enums on instrument, party and ownership_period
3. NCSC civil case type and manner-of-disposition codes on court_case
4. GLEIF ELF codes (and LEI for institutions) on business
5. courts-db ids on courts
6. PROV-O + SQL:2011 naming for provenance and the two clocks
7. FGDC/NENA/Pub 28 address component names and suffix tables
8. A BODS 0.4 export next to FtM

LADM, FIBO, MISMO, NIEM/ECF and IACA are reference material only. SALI, OSCRE, Akoma Ntoso, LKIF, ELI/ECLI, Popolo and schema.org can be skipped.

### Cited Findings
- Free with no fee:
  - PRIA (royalty-free, derivatives allowed with notice) — [PRIA v2.4.1 schema license](https://www.commissions.leg.state.mn.us/inactive/erer/report/PRIA_DOCUMENT_v2_4_1.pdf)
  - NCSC Guide (public PDF) — [State Court Guide v2.2.2](https://www.courtswv.gov/sites/default/pubfilesmnt/2023-10/State-Court-Guide-to-Statistical-Reporting.pdf)
  - GLEIF ELF and LEI files (free under GLEIF terms) — [GLEIF ELF](https://www.gleif.org/en/about-lei/iso-20275-entity-legal-forms-code-list); [GLEIF Golden Copy](https://www.gleif.org/en/lei-data/gleif-golden-copy/download-the-golden-copy)
  - FtM (MIT) — [FtM explorer](https://followthemoney.tech/explorer/schemata/CourtCase/)
  - FIBO (MIT) — [EDM Council FDTA response](https://fhfa.gov/sites/default/files/2024-10/34_EDM_Council.pdf)
  - FGDC address standard — [FGDC](https://fgdc.gov/standards/projects/address-data)
  - NAD schema — [DOT NAD](https://www.transportation.gov/gis/national-address-database)
  - NIEM — [NIEM 6.0](https://niem.github.io/niem-releases/6.0)
  - ECF — [ECF 5.01](https://docs.oasis-open.org/legalxml-courtfiling/ecf/v5.01/ecf-v5.01.html)
  - BODS — [BODS](https://standard.openownership.org/)
  - courts-db — [courts-db](https://free.law/projects/courts-db/)
- Free but gated or restricted:
  - RESO specs (EULA click-through) — [RESO specs](https://www.reso.org/specs/)
  - OSCRE IDM (registration; commercial license for software firms) — [OSCRE licensing](https://www.oscre.org/New-Website-Design/Licensing-to-Fit-Your-Needs)
  - SALI (CC BY-ND spec, MIT XML) — [SALI](https://sali.org/Using-the-LMSS)
- Paid or member-licensed:
  - MISMO (license required; $3,500 member benefit; 2018 non-member fee $1,500) — [MISMO licenses](https://www.mismo.org/standards-resources/additional-tools-and-resources/about-mismo-licenses); [NMP 2018](https://nationalmortgageprofessional.com/news/64979/mismo-announces-licenses-standards-collateral)
  - ISO 19152 LADM (sold by ISO and national bodies) — [Standards Australia](https://store.standards.org.au/product/as-nzs-iso-19152-2-2025)

### Inferences
Ranked adopt-first list. Effort: S = config/YAML + column, M = exporter or many crosswalks, L = remodel.

1. **RESO UPI as `parcel.upi` (computed alias), effort S.** Equity's parcel_uid already holds state+county FIPS + parcel id, so the UPI needs no new data. Payoff: a recognized cross-industry parcel key in exports. Check UPI parcel-number normalization before publishing.
2. **PRIA enums as crosswalk columns, effort S.**
   - `doc_types.yaml` gets `pria_code` (keep equity codes primary; LIS_PENDENS, MECHANICS_LIEN and HOA_LIEN map to `Other` + description or a CeRTNA/GSCCCA code)
   - a party-name relation type from AlsoKnownAs / FormerlyKnownAs / NowKnownAs
   - ownership_period vesting type (JointTenants, TenantsInCommon, CommunityProperty, FeeSimple, Leasehold)
   - parcel identifier kind
   
   Payoff: eRecording-native names for every recorded instrument, which most US recorders and e-recording vendors already use. Comply with the PRIA notice and inform-PRIA clause.
3. **NCSC case type + manner of disposition + status on court_case, effort S–M (one crosswalk per court).** Payoff: one national, precisely defined civil case vocabulary, e.g. "Seller Plaintiff (Debt Collection)", "Mortgage Foreclosure", "Unlawful Detainer", and default or summary judgment as non-trial dispositions. Keep the judgment-type enum home-grown, with statutes cited.
4. **GLEIF ELF on business (`elf_code`) + optional `lei` on institutional parties, effort S.** Payoff: ISO-coded legal forms next to the FtM-fingerprint normalizer, and a join to GLEIF parent chains for banks, servicers and debt buyers.
5. **courts-db ids on `config/courts*.yaml`, effort S.** Payoff: joins to CourtListener/RECAP. Keep equity ids where courts-db lacks trial courts.
6. **PROV-O + SQL:2011 naming conventions, effort S (docs + views).** Payoff: provenance and two-clock semantics that others can read; RDF/JSON-LD export becomes trivial later.
7. **Address components after FGDC-STD-016 / NENA CLDXF-US, with Pub 28 tables in `street_norm`, effort S–M.** Payoff: direct joins to the NAD and state NG9-1-1 address points.
8. **BODS 0.4 exporter next to `ftm.py`, effort M.** Payoff: interoperable, dated, sourced company-ownership statements. FtM stays the general export; note that its lien stack is lossy, and consider proposing upstream `Debt:collateral` and `RealEstate:parcelNumber`.

Reference only (do not remodel):
- LADM (paid; best conceptual check of RRR, lien ranking and lifespan versioning)
- FIBO (definition IRIs only)
- MISMO (license; only if ingesting servicing data)
- NIEM/ECF (only when parsing a source that emits them)
- IACA UCC (only for UCC feeds)

Skip: SALI LMSS, OSCRE, Akoma Ntoso, LKIF, ELI/ECLI, Popolo, schema.org.

Fit with the no-AI rule: everything above is a static code list, an identifier scheme or a naming convention. None needs a model. (GLEIF also published an ML tool for assigning ELF codes; avoid it and map by hand in YAML.) — [GLEIF/Sociovestix ML tool press release](https://www.gleif.org/newsroom/press-releases/machine-learning-new-open-source-tool-developed-by-gleif-and-sociovestix-labs-enables-organizations-everywhere-to-automatically-/2022-11-01_elf-codes-and-artificial-intelligence-developed-by-gleif-and-sociovestix-labs.pdf)

### Gaps
- Effort estimates are judgments from the repo layout. They are not measured.
- None of the crosswalks was built or tested in this session. Coverage gaps (e.g. how many equity doc types fall to PRIA `Other`, or how many equity courts exist in courts-db) are unquantified.
- License terms flagged above (RESO EULA, GLEIF terms, courts-db, IACA) should be read before publishing derived code lists in the public repo.
