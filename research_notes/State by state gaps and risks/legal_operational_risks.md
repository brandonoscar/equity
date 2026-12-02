# Legal and operational risks of an internal liens/judgments-to-owners records database (US federal + 50 states + DC)

Scope: the `equity` repo (deterministic matching, no AI, public records only, internal use, no
redistribution, no consumer reports). It answers one question: does a debtor own reachable real
property with equity behind "our lien" ([README](/home/user/equity/README.md)). So the realistic
operator is a judgment creditor, judgment buyer or lien investor, not a reseller. Research as of
2026-12-01. **Not legal advice.** Items marked **[LAWYER]** need counsel. This builds on
[Legal reads needed.md](/home/user/equity/reports/Legal%20reads%20needed.md) and
[Voter file access by state.md](/home/user/equity/reports/Voter%20file%20access%20by%20state.md).
Statute text cited to Cornell LII / official codes was relied on from the cited section; items
not re-verified this pass are flagged in Gaps.

What the repo already does (relevant to mitigations, read 2026-12-01):
- Polite HTTP: robots.txt honored per RFC 9309 (unreachable robots = disallow), fixed identifying
  User-Agent, per-host spacing, Crawl-delay obeyed, no auth — `src/equity/adapters/http.py`.
- Provenance on every row (source, record key, URI, retrieval time) and bitemporal tables
  (`ingested_at`/`superseded_at`) — README; `src/equity/quality/gates.py`.
- Restriction tags on sources (`no_redistribution`, `no_mailing_list`,
  `no_commercial_name_address_lists`) and sources held back pending a legal read — Legal reads needed.md.
- A name+ZIP review queue that never auto-accepts weak matches (`src/equity/matching/review.py`),
  a bankruptcy screen (`matching/bankruptcy.py`, task in progress), a death-record "check before
  acting" proposal (`docs/death_flag_proposal.md`), a statute-of-limitations/judgment-life table
  that refuses to run while values are null (`config/sol.yaml`), and homestead fields mapped for
  13 states (`docs/gaps.md`).

---

## 1. FCRA: when does an internal database become a "consumer report" / its operator a CRA?

### Takeaway
An internal database used only by its owner to decide whether and how to enforce the owner's own
judgments/liens is very unlikely to make the operator a consumer reporting agency, because CRA
status requires assembling information "for the purpose of furnishing consumer reports to third
parties." The risk flips to **High** the moment any output (a match, a "has equity" flag, a
list) is furnished to another party (affiliate, co-investor, client, collection agency, landlord,
employer, insurer) for an eligibility decision, or the system is used to screen tenants,
borrowers, employees or insurance applicants. The 2024 CFPB proposal that would have expanded
FCRA to data brokers was withdrawn in May 2025 and nothing has replaced it as of late 2026.

### Cited Findings
- "Consumer reporting agency" = any person which, for monetary fees, dues, or on a cooperative
  nonprofit basis, regularly engages in assembling or evaluating consumer credit information or
  other information on consumers "for the purpose of furnishing consumer reports to third
  parties" — [15 U.S.C. 1681a(f)](https://www.law.cornell.edu/uscode/text/15/1681a).
- "Consumer report" = any communication by a CRA of information bearing on a consumer's credit
  worthiness, credit standing, credit capacity, character, general reputation, personal
  characteristics, or mode of living, used or expected to be used or collected in whole or part
  as a factor in establishing eligibility for personal/family/household credit or insurance,
  employment, or another 1681b purpose; it excludes a report containing information solely as to
  transactions or experiences between the consumer and the person making the report
  (1681a(d)(2)(A)(i)) — [15 U.S.C. 1681a(d)](https://www.law.cornell.edu/uscode/text/15/1681a).
- Permissible purposes include a user who intends to use the information in connection with a
  credit transaction involving "the extension of credit to, or review or collection of an
  account of, the consumer" (1681b(a)(3)(A)), employment (3)(B), insurance underwriting (3)(C),
  a "legitimate business need" for a consumer-initiated transaction (3)(F) — [15 U.S.C.
  1681b](https://www.law.cornell.edu/uscode/text/15/1681b).
- CRA duties: reasonable procedures to limit furnishing to permissible purposes, including
  identifying users and certification of purpose (1681e(a)); "reasonable procedures to assure
  maximum possible accuracy" (1681e(b)); user notices (1681e(d)) — [15 U.S.C.
  1681e](https://www.law.cornell.edu/uscode/text/15/1681e). Willful noncompliance: actual or
  statutory damages of $100–$1,000, punitive damages and fees ([1681n](https://www.law.cornell.edu/uscode/text/15/1681n));
  negligent: actual damages and fees ([1681o](https://www.law.cornell.edu/uscode/text/15/1681o)).
- Standing limits internal-only exposure: in *TransUnion LLC v. Ramirez* (2021), only class
  members whose misleading OFAC alerts were actually disseminated to third parties had a concrete
  injury; inaccurate information sitting in an internal file did not, by itself, confer standing
  — [TransUnion v. Ramirez, 594 U.S. 413 (2021)](https://www.supremecourt.gov/opinions/20pdf/20-297_4g25.pdf).
- CFPB data broker rule (Regulation V, proposed Dec. 2024) withdrawn: the Federal Register notice
  withdraws it as of May 15, 2025, saying it did not align with the Bureau's current
  interpretation of the FCRA — [Federal Register, 2025-08644](https://www.federalregister.gov/documents/2025/05/15/2025-08644/protecting-americans-from-harmful-data-broker-practices-regulation-v-withdrawal-of-proposed-rule);
  [Mondaq summary](https://www.mondaq.com/unitedstates/new-technology/1625766/cfpb-withdraws-proposed-data-broker-rule).
  2026 commentary: never finalized, not in effect, coverage decided case-by-case under existing
  definitions — [PrivacyOn 2026](https://www.privacyon.com/blog/cfpb-data-broker-rule-withdrawn-what-it-means-in-2026).
  No search result reported a new proposal through December 2026.
- On May 12, 2025 the CFPB also withdrew 67 guidance documents, including the 2021 advisory
  opinion on **name-only matching** (86 FR 62468), which said matching on first and last name
  alone is not a reasonable 1681e(b) procedure, and the 2022 interpretive rule on permissible
  purposes (87 FR 41243) — [CFPB withdrawn guidance list](https://www.consumerfinance.gov/compliance/guidance/withdrawn-guidance/);
  [NCLC](https://library.nclc.org/companion-material/fair-credit-reporting-name-only-matching-procedures-86-fed-reg-62468-nov-10-2021);
  [JD Supra on rental screening impact](https://www.jdsupra.com/legalnews/cfpb-s-withdrawal-of-interpretive-9264859).
  NCLC argues the withdrawn guidance still reflects the statute; withdrawal does not change 1681e(b)
  itself — same sources.
- Industry precedent on public-record identity quality: under the 2017 National Consumer
  Assistance Plan the three nationwide CRAs adopted minimum personal-identifier standards and a
  90-day refresh for civil public records; in July 2017 they removed all civil judgments and about
  half of tax liens, and the remaining tax liens in 2018 — [CFPB blog](https://www.consumerfinance.gov/about-us/blog/removal-public-records-has-little-effect-consumers-credit-scores);
  [CFPB Quarterly Consumer Credit Trends, Feb 2018](https://files.consumerfinance.gov/f/documents/cfpb_consumer-credit-trends_public-records_022018.pdf).
  About 6% of consumers had a judgment or lien in June 2017 and ~83% of them lost one or more in
  July 2017 (CFPB blog gives ~80%) — same sources.
- California, Texas and Oregon data-broker laws exclude FCRA-covered entities; Vermont does not —
  [CLA comparative analysis](https://calawyers.org/privacy-law/data-broker-regulation-framework-a-comparative-analysis-of-california-texas-vermont-and-oregon/)
  (secondary).

### Inferences
- **Internal enforcement of own judgments = low FCRA risk.** The operator assembles data for its
  own decisions, not "for the purpose of furnishing ... to third parties," so 1681a(f) is not met.
  Even if the operator ever *obtained* real consumer reports from a CRA (e.g., credit header for
  skip tracing), collection of an account the operator owns is a listed permissible purpose under
  1681b(a)(3)(A); whether a purchased judgment is an "account" of a "credit transaction" is the
  kind of edge to confirm **[LAWYER]**.
- **Triggers that convert it to FCRA territory (High severity):** (1) furnishing match results,
  "equity" scores or lists to any third party — including an affiliate, a fund LP, a co-buyer or
  a contingency collector — where they are used or expected to be used for credit, insurance,
  employment, housing/tenant screening or another 1681b purpose; (2) selling or licensing access;
  (3) using the data to decide whether to extend credit (e.g., seller financing, refinancing or
  "debt relief" offers to debtors) — then the operator is a *user* and adverse-action duties
  (1681m) may apply; (4) tenant screening or employment screening of anyone. Judgments and liens
  bear on "credit worthiness," so any such communication is a consumer report by content.
- The NCAP history is the strongest comparable-practice signal: the national CRAs concluded
  that court/recorder judgment and lien records often lack enough identifiers to attach them to
  a person accurately. Name-only or name+ZIP matches in this repo should be treated as leads, not
  facts, which the review queue already does.
- Even without FCRA, an inaccurate match acted on (a levy, a lien notice, a lawsuit against the
  wrong person) creates exposure under FDCPA (if a debt collector), state UDAP laws, abuse of
  process, slander of title and defamation; see section 6.

### Gaps
- Whether the CFPB or FTC issued any new FCRA data-broker interpretation in 2026 beyond the
  withdrawals: no source found.
- FTC enforcement precedents on name-matching in tenant screening (RealPage 2018, $3M; TransUnion
  Rental Screening 2023, $15M with CFPB) are recalled from background knowledge and were not
  re-verified this pass.
- No authoritative source located on whether a judgment buyer pulling credit header/skip-trace
  data has a 1681b(a)(3)(A) purpose for an assigned non-credit judgment (e.g., tort judgment).

---

## 2. FDCPA / Regulation F and state collection and judgment-buyer licensing

### Takeaway
Using the database to *decide* which judgments to buy or enforce is not itself regulated
collection activity. Contacting debtors, filing enforcement, or buying consumer judgments in bulk
can make the operator a "debt collector" (FDCPA "principal purpose" prong, even after *Henson*)
and in many places requires a state or city collection/debt-buyer license (California DCLA, NYC
DCWP, Illinois Collection Agency Act now 205 ILCS 740, among ~30+ licensing states). Regulation F
then governs communication frequency, third-party contact, time-barred debt and validation.

### Cited Findings
- FDCPA "debt collector": any person who uses interstate commerce or the mails in a business
  "the principal purpose of which is the collection of any debts," or who regularly collects
  debts "owed or due or asserted to be owed or due another"; "debt" means a consumer obligation
  arising from a transaction primarily for personal, family or household purposes —
  [15 U.S.C. 1692a(5)-(6)](https://www.law.cornell.edu/uscode/text/15/1692a).
- *Henson v. Santander* (2017): a company that buys defaulted debt and collects it for its own
  account is not collecting debts "owed ... another"; the Court expressly did not decide the
  "principal purpose" prong — [Henson v. Santander Consumer USA, 582 U.S. 79 (2017)](https://www.supremecourt.gov/opinions/16pdf/16-349_6j37.pdf).
- Regulation F (12 C.F.R. part 1006) governs FDCPA debt collectors: communication times and
  places (1006.6(b)), third-party communications (1006.6(d)), location-information contacts
  (1006.10), a 7-calls-in-7-days presumption (1006.14(b)), ban on suing or threatening suit on
  time-barred debt (1006.26(b)), passive credit reporting limits (1006.30(a)), and the validation
  notice (1006.34) — [eCFR 12 CFR part 1006](https://www.ecfr.gov/current/title-12/chapter-X/part-1006).
  Statutory third-party contact ban and location-information rule: [15 U.S.C. 1692b](https://www.law.cornell.edu/uscode/text/15/1692b),
  [1692c(b)](https://www.law.cornell.edu/uscode/text/15/1692c); civil liability up to $1,000
  individual statutory damages plus class damages up to the lesser of $500,000 or 1% of net worth
  — [1692k](https://www.law.cornell.edu/uscode/text/15/1692k).
- FTC 2011 policy statement on decedents' debts: collectors may contact the spouse, executor/
  administrator or person with authority to pay from the estate, must not imply relatives are
  personally liable, and when seeking the person with authority may say only that they wish to
  discuss the decedent's bills — [76 FR 44915 (July 27, 2011)](https://www.govinfo.gov/content/pkg/FR-2011-07-27/html/2011-18904.htm).
- **California**: the Debt Collection Licensing Act (eff. Jan. 1, 2022, DFPI) requires a license
  for debt collectors and debt buyers collecting from California residents, including from out of
  state; "debt collector" includes "debt buyer" — [DFPI](https://dfpi.ca.gov/regulated-industries/debt-collection-licensee/);
  [Alston & Bird](https://www.alstonconsumerfinance.com/california-enacts-debt-collector-licensure-law/).
  DFPI DCLA rulemaking (PRO 05-21) was still in pre-filing drafts in Oct. 2025 — [DFPI draft](https://dfpi.ca.gov/wp-content/uploads/2025/10/PRO-05-21-TEXT-DCLA-3rd-Prefiling.pdf).
  One vendor says owning California consumer debt requires a license even without active
  collection — [Cornerstone Licensing](https://cornerstonelicensing.com/blog/debt-collection-licensing-california)
  (secondary, unverified).
- **New York City**: DCWP says all debt buyers must hold a DCWP debt collection agency license
  to collect from NYC consumers, including attorneys and law firms acting as debt buyers, in-state
  or out-of-state — [NYC Business portal](https://nyc-business.nyc.gov/nycbusiness/description/debt-collection-agency-license);
  [DCWP glossary (Sept. 2026)](https://www.nyc.gov/assets/dca/downloads/pdf/consumers/Glossary-CommonDebtCollectionTerms-English-Only.pdf).
  New York State has no statewide collector license; bill S4271/A5537 reported pending —
  [msbureau](https://msbureau.com/blog/new-york-debt-collection-laws-2026/) (secondary).
- New York judgment assignees: a person other than the party recovering a judgment who becomes
  entitled to enforce it must file the instrument of authority with the clerk — [CPLR 5019(c)](https://www.nysenate.gov/legislation/laws/CVP/R5019).
- **Illinois**: the Collection Agency Act has been recodified at 205 ILCS 740 (sections "was 225
  ILCS 425"), amended by Public Act 104-149; debt buyers (buying delinquent or charged-off
  consumer debt for collection) are subject to the Act — [205 ILCS 740/2](https://ilga.gov/legislation/ilcs/documents/020507400K2.htm);
  [P.A. 104-149](https://ilga.gov/Legislation/PublicActs/View/104-0149).

### Inferences
- **Database building and internal analysis: Low.** No communication with a consumer occurs.
- **Buying consumer judgments in volume: Medium–High.** A business whose principal purpose is
  enforcing purchased consumer judgments is a candidate "principal purpose" debt collector
  (several circuits have so held post-*Henson*; see Gaps) and very likely a licensed "debt buyer"
  in CA, NYC and IL. Licensing turns on where the *debtor* lives, so the database should know the
  debtor's state and city (NYC, also some other NY cities) for every judgment.
- **Which debts are FDCPA "debts":** consumer-credit judgments yes; property tax liens, code
  enforcement fines and most government assessments generally do not arise from a consumer
  "transaction" (courts have so held for property taxes) — confirm per debt kind **[LAWYER]**. The
  repo's `config/debt_kinds.yaml` is the natural place to tag each debt kind
  `fdcpa_consumer_debt: true/false/unknown`.
- **Third-party contact risk is specific to this repo:** a property-owner graph reveals relatives,
  co-owners, LLC officers and neighbors. Contacting any of them about the debt (beyond location
  information under 1692b/1006.10) is a 1692c(b) violation; an LLC officer is not the debtor
  unless personally liable.
- Time-barred and expired judgments: suing or threatening on an expired judgment is a
  1006.26(b) issue, which ties to the SOL table (section 6).

### Gaps
- No primary source found on whether California's DCLA or NYC's rule treats a purchased *court
  judgment* (as opposed to charged-off consumer credit) as a covered "debt"; vendor sources
  conflict on passive ownership. **[LAWYER]**
- Circuit cases applying the principal-purpose prong to debt buyers (e.g., *Barbato v. Greystone
  Alliance*, 3d Cir. 2019) are recalled, not re-verified this pass.
- No consolidated, current 51-jurisdiction list of collection-agency/debt-buyer licensing states
  was retrieved; Illinois exemption text (205 ILCS 740/8.6) and the Act's sunset status after
  P.A. 104-149 not confirmed.
- No state found that licenses "judgment buyers" as a separate category; this was not
  systematically searched.

---

## 3. DPPA, voter-file restrictions, Daniel's Law and judge/official privacy laws

### Takeaway
DPPA is a **Low** risk for a property/court-records database because those records are not
motor vehicle records, and its litigation exception expressly covers judgment enforcement; it
becomes relevant only if DMV-derived data (some skip-trace vendors, plate lookups) enters the
system. Voter files are the larger restriction: 35 jurisdictions bar this use (prior repo
research). Daniel's Law (NJ) is the sharpest privacy risk where any covered person's address is
*disclosed*; liability is strict for actual damages per the NJ Supreme Court (Aug. 2026), and
constitutionality is still pending at the Third Circuit. A growing set of states protect judges'
and officials' addresses, mostly in government records and against posting/sale.

### Cited Findings
- DPPA permissible uses include "use in connection with any civil, criminal, administrative, or
  arbitral proceeding ... including the service of process, investigation in anticipation of
  litigation, and the execution or enforcement of judgments and orders" (2721(b)(4)); resale and
  redisclosure limits and a 5-year record-keeping duty for resellers (2721(c)) —
  [18 U.S.C. 2721](https://www.law.cornell.edu/uscode/text/18/2721). Civil action: actual damages
  not less than liquidated damages of $2,500, punitive damages, fees —
  [18 U.S.C. 2724](https://www.law.cornell.edu/uscode/text/18/2724).
- *Maracich v. Spears* (2013): the litigation exception does not cover using DMV data to solicit
  clients — [Maracich v. Spears, 570 U.S. 48 (2013)](https://www.supremecourt.gov/opinions/12pdf/12-25_5426.pdf).
- Voter files: 16 of 51 jurisdictions allow a private locate-and-link use (10 unrestricted: AK,
  AR, CO, DC, FL, MI, MS, NC, OH, WI; 6 conditional: ID, IN county route, NJ, RI, SC, TX); 35
  prohibit; penalties run up to felonies in AZ and IL; CT and AL bans also reach data already
  held; NJ omits Daniel's Law covered persons at source — [Voter file access by state.md](/home/user/equity/reports/Voter%20file%20access%20by%20state.md)
  (prior repo research with primary citations).
- Daniel's Law (N.J.S.A. 56:8-166.1): covered judges, prosecutors, law enforcement and families
  may demand in writing that entities not disclose home addresses or unpublished phone numbers;
  entities must comply within 10 (business) days — [Lawsignals summary](https://lawsignals.com/data-privacy/data-brokers-laws)
  (secondary). Atlas Data Privacy Corp. has sent mass notices on behalf of covered persons and
  filed nearly 200 suits against companies that did not comply within ten days —
  [EPIC amicus](https://epic.org/epic-asks-third-circuit-to-recognize-that-not-all-data-protection-laws-are-unconstitutional/);
  [Bloomberg Law](https://news.bloomberglaw.com/us-law-week/us-judges-addresses-exposed-despite-privacy-law-report-says).
- The district court upheld the law; on appeal (3d Cir. No. 25-1555) the panel certified the
  mental-state question; on Aug. 12, 2026 the NJ Supreme Court held the statute "contains no
  mental state requirement for claims in which the plaintiff seeks actual damages under Section
  166.1(c)(1)"; the case returns to the Third Circuit for the First Amendment question —
  [Clark Hill](https://www.clarkhill.com/news-events/news/nj-supreme-court-daniels-law-atlas-data-privacy-decision/);
  [NJ Supreme Court opinion A-8-25](https://www.njcourts.gov/system/files/court-opinions/2025/a_8_25.pdf);
  [Justia docket 25-1555](https://dockets.justia.com/docket/circuit-courts/ca3/25-1555).
  No Third Circuit merits decision found as of Dec. 2026.
- NJ parcel layers already redact owner names (Daniel's Law) — [docs/phase0.md](/home/user/equity/docs/phase0.md) line 200, 215.
- Federal Daniel Anderl Judicial Security and Privacy Act covers federal judges only (not state
  judges or prosecutors); the judiciary sends removal demands to data brokers on judges' behalf —
  [Frontline Privacy](https://frontlineprivacy.com/laws/lieu-act); [Response Technologies](https://response-technologies.com/daniel-anderl-judicial-security-privacy-act/)
  (secondary). A Feb. 2026 report (led by Atlas's founder, an interested party) found federal
  judges' addresses still widely online — [Bloomberg Law](https://news.bloomberglaw.com/us-law-week/us-judges-addresses-exposed-despite-privacy-law-report-says);
  [Florida Bar News](https://www.floridabar.org/the-florida-bar-news/study-finds-judges-home-addresses-remain-online-despite-federal-privacy-law/).
- State judicial/official privacy laws found: **Wisconsin** (Wis. Stat. 757.07: data brokers must
  stop selling/licensing/making available a judicial officer's personal information within 10
  business days of a written request) — [Justia](https://law.justia.com/codes/wisconsin/chapter-757/section-757-07/);
  **Rhode Island** (2025 act barring data brokers from selling, licensing, trading or making
  available protected individuals' information) — [Workplace Privacy Report](https://www.workplaceprivacyreport.com/2025/08/articles/data-privacy/rhode-island-takes-steps-to-safeguard-judicial-officer-security/);
  **Texas** HB 5081 (eff. Sept. 1, 2025: prohibits any person, including a data broker, from
  publicly posting protected personal information) — [bill analysis](https://capitol.texas.gov/tlodocs/89R/analysis/pdf/HB05081S.pdf);
  **Maryland** Judge Andrew F. Wilkinson Judicial Security Act (judges and families) —
  [EPIC one-pager](https://epic.org/wp-content/uploads/2025/03/Data-Broker-Harms-to-Public-Officials-One-Pager.pdf);
  **Illinois** Judicial Privacy Act (2012; government and private businesses; removal and
  restriction on online posting) — [Public Citizen tracker (June 9, 2026)](https://www.citizen.org/article/tracker-state-legislation-to-protect-public-officials/).
  Public Citizen also lists official-privacy laws in AL (2023, doxxing crime), AZ (2023, record
  removal), CO (2022, internet removal for at-risk persons), FL (2024, records exemption for
  judicial staff), HI (2024), IN (2026), MD (2024, records), MN (2026, candidate addresses), NM
  (2023), OK (2026, publication causing fear), VA (2026); California AB 883 (expedited removal
  for judges/officials) listed as pending — same source.

### Inferences
- **DPPA: Low** if no DMV-derived field ever enters the system. Add a source-kind guard: any
  adapter whose source is a motor-vehicle record or a vendor feed containing DMV data must carry a
  `dppa_permissible_use` tag (only 2721(b)(4) enforcement of a judgment the operator holds) and
  never feed outreach lists.
- **Voter files: High in 35 jurisdictions, Low–Medium elsewhere.** Repo already tracks this
  (`src/equity/adapters/voter_files.py`, `docs/voter_file_requests.md`). Voter-derived fields
  must be segregated from any mail/contact workflow in ID, IN, NJ, SC, TX.
- **Daniel's Law and peers: Medium for internal use, High on any disclosure.** "Disclose" under
  Daniel's Law is broad (selling, providing, posting, mailing), but a database that never
  discloses an address to a third party is not the business model Atlas targets. Risk rises if
  match output or address lists leave the company (vendors, collectors, co-investors) or if the
  operator receives an Atlas-style notice and keeps sharing. Because NJ now has no mental-state
  requirement for actual damages, notices must be honored within 10 business days even if they
  arrive in bulk. **[LAWYER]** on whether internal sharing with a contractor (e.g., a process
  server or collection law firm) is "disclosure."
- The operator, as a judgment creditor, may lawfully need a covered person's address for
  service/levy; that should go through counsel, not through the database's general export.

### Gaps
- No authoritative, current 51-jurisdiction list of judge/official address laws; NCSL/NCSC
  sources not surfaced. New York and California enacted status not confirmed (CA AB 883 pending
  per Public Citizen, June 2026).
- Exact text of the Daniel Anderl Act data-broker provisions (Pub. L. 117-263) not read.
- State DPPA analogues (e.g., California Vehicle Code) not researched.

---

## 4. CCPA/CPRA, the California Delete Act (DROP) and state data-broker registration

### Takeaway
For an internal, no-sale operation, California's Delete Act and the VT/OR registration laws
likely do not apply because they define a data broker by *selling or licensing* personal data to
third parties; CCPA also excludes information lawfully made available from government records.
**Texas is the exception to watch:** since Sept. 1, 2025 its definition no longer requires a sale
and its threshold counts revenue from processing personal data not collected from the individual
— an internal-use operator monetizing judgments could arguably fall in. Any sale, license or
paid sharing of match output makes California registration (and DROP deletions every 45 days,
$200/day per unprocessed request) mandatory.

### Cited Findings
- California data broker = a business that "knowingly collects and sells to third parties the
  personal information of a consumer with whom the business does not have a direct
  relationship"; CCPA definitions (business, sell, personal information) are incorporated —
  [Cal. Civ. Code 1798.99.80](https://california.public.law/codes/ca_civ_code_section_1798.99.80).
- CCPA "personal information" does not include "publicly available" information, defined to
  include information lawfully made available from federal, state or local government records —
  [Cal. Civ. Code 1798.140(v)](https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=CIV&sectionNum=1798.140)
  (subdivision lettering has shifted across amendments; confirm current lettering).
- DROP: starting Aug. 1, 2026 registered brokers must access DROP at least once every 45 days and
  process deletion requests (matching includes inferences; obligations flow to service providers
  and contractors); fine $200 per day per deletion request — [CalPrivacy DROP for brokers](https://privacy.ca.gov/drop-for-data-brokers/);
  [Fenwick](https://www.fenwick.com/insights/publications/dont-drop-ball-upcoming-changes-california-delete-act-five-key-steps-companies).
  First Delete Act enforcement (also CCPA) against LocateSmarter announced Aug. 13, 2026 —
  [Governor's office](https://www.gov.ca.gov/2026/08/13/icymi-california-takes-historic-action-against-data-brokers/).
  500,000+ Californians had filed DROP requests by Aug. 25, 2026 — [EPIC](https://epic.org/?p=48000).
  Delete Act regulations approved Nov. 2025 — [CPPA](https://cppa.ca.gov/announcements/2025/20251113.html).
- Registration fees: Texas $300/yr; California $6,000 (secondary); VT and OR have no minimum
  thresholds; CA and VT require "knowingly" collecting and selling — [Bloomberg Law / summaries](https://news.bloomberglaw.com/us-law-week/more-states-aim-to-rein-in-track-broker-sales-of-personal-data);
  [CLA analysis](https://calawyers.org/privacy-law/data-broker-regulation-framework-a-comparative-analysis-of-california-texas-vermont-and-oregon/).
- **Vermont** Act 138 (H.211, signed June 16, 2026) narrows "direct relationship" to intentional
  interaction to obtain a product/service; exercising a right or verifying identity does not
  create one — [Act 138 as enacted](https://legislature.vermont.gov/Documents/2026/Docs/ACTS/ACT138/ACT138%20As%20Enacted.pdf);
  [Legal 500](https://www.legal500.com/intelligence/united-states/privacy/vermont-strengthens-its-data-broker-law).
- **Texas** SB 2121 (eff. Sept. 1, 2025): data broker = "a business entity that collects,
  processes, or transfers personal data that the business entity did not collect directly from
  the individual linked or linkable to the data"; applies if in a 12-month period it derives more
  than 50% of revenue from processing or transferring such data, or derives revenue from such data
  of more than 50,000 individuals; penalties $100/day up to $10,000 per 12 months; SB 1343 adds
  TDPSA rights disclosures — [WilmerHale](https://www.wilmerhale.com/en/insights/blogs/wilmerhale-privacy-and-cybersecurity-law/20250904-texas-expands-and-modifies-data-broker-registration-law);
  [SB 2121 enrolled text](https://capitol.texas.gov/tlodocs/89R/billtext/html/SB02121F.htm).
- **Oregon** follows California's structure (no direct relationship + sell/license) —
  [Bloomberg Law summary](https://news.bloomberglaw.com/business-and-practice/data-broker-rules-from-regulators-may-catch-businesses-off-guard).
  Some 2026 commentary says Connecticut and New Jersey now maintain broker registries —
  [DataGrail](https://www.datagrail.io/blog/data-privacy/data-broker-compliance/) (unverified).

### Inferences
- **California: Low** while nothing is sold/licensed and only government-record data is held;
  **High** if match output is ever sold or shared for value (a referral fee, a portfolio sale with
  data, a lead sale). Note that "publicly available" covers government records but *derived*
  linkages and inferences (e.g., "owns equity," a resolved identity across sources) are arguably
  not themselves government records; Fenwick notes DROP deletion covers inferences. **[LAWYER]**
- **Texas: Medium.** If the operator's revenue comes from enforcing judgments located through
  processing personal data of >50,000 Texans not collected from them, the revenue-from-data test
  may read on it. A $300 registration is cheap insurance; get a read **[LAWYER]**.
- **Vermont/Oregon: Low** unless sale/licensing occurs.
- **Comprehensive state privacy laws** (~20 states) generally exempt publicly available
  information and have revenue/volume thresholds; still, an internal deletion/suppression process
  is low cost and covers DROP if the operator ever crosses into "sale."

### Gaps
- Oregon statute text (ORS 646A.593) and any 2025–26 amendments not read; CT/NJ registry claim
  unverified.
- Whether California's Delete Act audit requirement (independent audits every three years from
  2028) applies was not verified.
- Comprehensive state privacy laws' treatment of public-records-derived inferences not
  researched state by state.

---

## 5. Scraping, CFAA, terms of service, robots.txt and commercial-use records statutes

### Takeaway
Fetching public, no-login government web pages is low CFAA risk after *Van Buren* and *hiQ*;
the live risks are (a) circumventing technical barriers (CAPTCHAs, blocks, logins), (b) contract
claims where the operator accepted terms (click-through disclaimers, license agreements, county
data-request forms), and (c) state public-records statutes that restrict *commercial* use of
name/address lists (WA, IN, AZ, MT, KY-style certifications) and county license terms. The repo's
robots.txt handling and restriction tags already address much of this.

### Cited Findings
- *Van Buren* (2021): "exceeds authorized access" covers entering parts of a system one is not
  entitled to access (a "gates-up-or-down" inquiry), not misuse of information one may access —
  [Van Buren v. United States, 593 U.S. 374 (2021)](https://www.supremecourt.gov/opinions/20pdf/19-783_k53l.pdf).
- *hiQ v. LinkedIn* (9th Cir. 2022, after remand in light of *Van Buren*): accessing publicly
  available profiles likely is not access "without authorization" under the CFAA —
  [hiQ Labs v. LinkedIn, 31 F.4th 1180](https://cdn.ca9.uscourts.gov/datastore/opinions/2022/04/18/17-16783.pdf).
- *Meta v. Bright Data* (N.D. Cal. Jan. 23, 2024): Meta's terms did not bar logged-off scraping of
  public data; a logged-off scraper is a visitor to whom the terms do not apply; tortious
  interference claim continued — [Farella Braun](https://www.fbm.com/technology/publications/major-decision-affects-law-of-scraping-and-online-data-collection-meta-platforms-v-bright-data/);
  [TechCrunch](https://techcrunch.com/2024/01/24/court-rules-in-favor-of-a-web-scraper-bright-data-which-meta-had-used-and-then-sued);
  [Proskauer](https://www.proskauer.com/blog/california-court-issues-noteworthy-decision-on-breach-of-contract-claims-in-web-scraping-dispute).
- Robots Exclusion Protocol is a standard, not law: RFC 9309 sets crawler behavior (e.g., 4xx
  "unavailable" = no restrictions; 5xx/unreachable = complete disallow) — [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html);
  implemented in `src/equity/adapters/http.py`.
- Repo-specific commercial-use and license restrictions already identified: WA RCW 42.56.070(9)
  ("lists of individuals requested for commercial purposes"; King County sales file not loaded);
  IN IC 5-14-3-3(f); AZ A.R.S. 39-121.03(D) (treble fee for undisclosed commercial purpose); MT MCA
  2-6-1017; Genesee County MI "not to sell, loan or otherwise convey"; Maricopa "internal use only
  ... written authorization"; TN layer "state agencies with approved access" — [Legal reads needed.md](/home/user/equity/reports/Legal%20reads%20needed.md).
- PACER terms bar automated harvesting that avoids billing; CourtListener robots blocks crawling
  and commercial-scale API use reportedly needs an agreement; a WV county recorder (FROM SEARCH
  product) puts every request behind reCAPTCHA — [docs/phase0.md](/home/user/equity/docs/phase0.md)
  lines 71, 76, 128.

### Inferences
- **CFAA: Low** for no-login public pages; **Medium–High** for any CAPTCHA solving, IP rotation to
  evade blocks, reuse of credentials, or "deep linking" past an access-denied gate (the gate is
  "down"); state computer-crime laws (e.g., Cal. Penal Code 502) can be broader **[LAWYER]**.
  Rule for adapters: a CAPTCHA, login, or explicit block = stop and record `access_blocked`.
- **Contract/ToS: Medium** where the adapter clicks through or the operator signed a data
  request form (it is then a party to the terms); hiQ itself ultimately lost on breach of
  contract (see Gaps). Track `terms_url`, `terms_summary` and the accepted-terms snapshot in the
  `source` table (already in the schema design: `docs/phase0.md` line 278).
- **Commercial-use list statutes: Medium, state-specific.** Whether internal judgment enforcement
  is a "commercial purpose" is unresolved; WA, IN, AZ (and similar KY, MO-style definitions of
  monetary gain) are the ones to resolve **[LAWYER]**. Keep the existing tags and make them
  enforceable at query/export time, not just labels.

### Gaps
- hiQ's later loss on breach of contract and its Dec. 2022 consent judgment are from background
  knowledge and were not re-verified this pass.
- Kentucky KRS 61.874/61.8745 commercial-purpose certification and penalties not verified.
- No systematic survey of county recorder/assessor bulk-data license terms beyond those already
  recorded in the repo.

---

## 6. Operational risks: false matches, stale data, bankruptcy, judgment life, homestead, deceased debtors, provenance, security

### Takeaway
For internal use, the dominant risks are operational: acting on a wrong-person match or a dead
lien (satisfied, expired, discharged, stayed, exempt) creates liability (bankruptcy stay
violations with punitive damages, FDCPA/state UDAP, wrongful levy, slander of title) far more
likely than any registration statute. Every action-driving fact needs a strong identity match, a
fresh status check against the controlling court/recorder, and a bankruptcy/death screen.

### Cited Findings
- Automatic stay: filing a petition stays acts to collect, to create/perfect/enforce liens
  against property of the estate or the debtor (362(a)); an individual injured by a willful
  violation recovers actual damages, fees and in appropriate cases punitive damages (362(k)) —
  [11 U.S.C. 362](https://www.law.cornell.edu/uscode/text/11/362).
- Discharge injunction bars acts to collect discharged debts as personal liabilities —
  [11 U.S.C. 524(a)](https://www.law.cornell.edu/uscode/text/11/524). Civil contempt for
  violating a discharge order applies where there is "no fair ground of doubt" the conduct was
  barred — [Taggart v. Lorenzen, 587 U.S. 554 (2019)](https://www.law.cornell.edu/supremecourt/text/18-489).
  A lien on real property generally survives discharge as an in rem claim — [Johnson v. Home State
  Bank, 501 U.S. 78 (1991)](https://www.law.cornell.edu/supremecourt/text/501/78) — but a debtor
  may avoid a judicial lien that impairs an exemption (e.g., homestead) —
  [11 U.S.C. 522(f)](https://www.law.cornell.edu/uscode/text/11/522).
- Judgment life varies by state, e.g., California money judgments are enforceable 10 years and
  renewable ([CCP 683.020](https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=CCP&sectionNum=683.020));
  New York's judgment lien on real property lasts 10 years ([CPLR 5203](https://www.nysenate.gov/legislation/laws/CVP/R5203))
  while the judgment itself is presumed paid after 20 years ([CPLR 211(b)](https://www.nysenate.gov/legislation/laws/CVP/211)).
  The repo's `config/sol.yaml` is all-null "filled in by Brandon, never by code" and rules refuse
  to run on nulls — [config/sol.yaml](/home/user/equity/config/sol.yaml).
- Homestead: Florida ([Fla. Const. art. X, s. 4](http://www.leg.state.fl.us/statutes/index.cfm?submenu=3#A10S04))
  and Texas ([Tex. Const. art. XVI, s. 50](https://statutes.capitol.texas.gov/Docs/CN/htm/CN.16.htm))
  protect homesteads from most judgment creditors without a dollar cap (acreage limits apply);
  WV non-bankruptcy homestead is $5,000 and bankruptcy homestead $35,000 — [docs/phase0.md](/home/user/equity/docs/phase0.md)
  line 134. Homestead fields are mapped in 13 states — [docs/gaps.md](/home/user/equity/docs/gaps.md).
- Deceased debtors: an exact-name join of Cook County debtors to Medical Examiner death lists
  found 247 names / 3,990 judgments / $13.06M, of which 65 names had judgments entered after the
  death date; lists carry no address or DOB, so most are likely different people —
  [docs/death_flag_proposal.md](/home/user/equity/docs/death_flag_proposal.md). FTC limits on
  contacting relatives of decedents — [76 FR 44915](https://www.govinfo.gov/content/pkg/FR-2011-07-27/html/2011-18904.htm).
- Identifier sparsity of public records was why national CRAs dropped civil judgments and tax
  liens in 2017–2018 (NCAP minimum identifiers; 90-day refresh) — [CFPB](https://files.consumerfinance.gov/f/documents/cfpb_consumer-credit-trends_public-records_022018.pdf).
- Breach notification: all 50 states and DC have breach-notification laws (survey as of Jan. 1,
  2026); only 20 states set numeric consumer-notice deadlines; California SB 446 (2025) set a
  30-day consumer deadline — [Privacy Rights Clearinghouse 2026](https://privacyrights.org/resources-tools/reports/data-breach-notification-laws-50-state-survey-2026-edition).
  Oklahoma SB 626 revised its law effective Jan. 1, 2026 — [Perkins Coie 2025 update](https://perkinscoie.com/insights/update/2025-breach-notification-law-update).

### Inferences (operational risk notes, by risk)
- **False matches (High):** common names, Sr./Jr./II (father/son at the same address), spouses,
  condo/apartment units sharing a street address, LLCs with similar names, nickname/typo rules.
  The repo's nickname, one-letter-typo, middle-initial and same-address rules raise recall and
  also raise false positives; `review.py` labels them but does not block action. Need an
  action gate: no action on name-only, name+ZIP, or any `review` category without a second
  independent identifier (exact address match at lien date, DOB/birth year from a lawful source,
  case-file address, parcel deed vesting) and human sign-off.
- **Unit-level addresses:** parcel situs often omits units; an "at_property" or
  "at_owner_occupied_property" match in a multi-unit building is not ownership.
- **Stale data (High):** property sold after lien (repo has `owned_at_lien`, `sale_watch.py`,
  bitemporal supersession), judgments satisfied/vacated/appealed, liens released, tax liens
  redeemed. Release/satisfaction instruments are often filed in a different index or not
  digitized; absence of a release is not proof the lien is open.
- **Judgment expiration/SOL (High):** `sol.yaml` nulls block rules — good; add per-judgment
  computed `enforceable_until` and `lien_expires_on` and suppress expired ones from any
  action-eligible output; renewal filings must be ingested to avoid false "expired".
- **Bankruptcy (High):** RSS feeds give 24 hours of entries and no docket text
  (`docs/phase0.md` line 126); feed gaps mean missed petitions. Before any action: a fresh
  PACER/bankruptcy check by name + last address; treat dismissed/closed cases as needing a
  discharge check (524) and lien-avoidance (522(f)) check.
- **Homestead/exemptions (Medium–High):** equity on a homestead in FL/TX is largely unreachable;
  other states cap. An "equity" score that ignores exemptions overstates recoverability and can
  push wrongful enforcement.
- **Deceased debtors (Medium):** route to probate claim, not debtor contact.
- **Provenance/audit (Medium):** strong already; add an action log (who acted on which match, on
  what evidence snapshot, when) so any challenged action can be reconstructed.
- **PII security (Medium):** the review queue parquet "names people" and is git-ignored
  (`review.py` docstring); there is no evidence in the repo of encryption at rest, access
  controls or retention limits for derived files. A breach of linked debt + address data
  triggers notice duties only for listed data elements (typically name plus SSN, DL, account
  numbers), so public-record-only data may fall outside most statutes, but reputational and
  Daniel's-Law-style harms remain.

### Gaps
- No per-state table of judgment life, renewal, lien duration or homestead amounts was compiled
  here; `config/sol.yaml` and the homestead config remain owner tasks.
- Whether breach-notification statutes in any state cover public-records-only datasets was not
  researched.
- No source quantifying false-match rates for public-record judgment linking beyond the NCAP
  history.

---

## 7. Mitigations comparable operations use, and a consolidated risk register

### Takeaway
Comparable regulated operations (national CRAs, tenant screeners, licensed debt buyers, people
search firms facing Daniel's Law and DROP) rely on: multi-identifier matching with human review;
minimum-identifier and refresh standards for public records; documented permissible purpose and
use limits; suppression lists honored on short clocks (10 business days for Daniel's Law, 45 days
for DROP); retention limits; and source-level provenance and terms tracking. The repo has the
provenance, review-queue and source-tagging foundations; it lacks an enforced action gate,
suppression/opt-out handling, use-purpose logging, retention rules and security controls.

### Cited Findings
- NCAP minimum identifiers and 90-day refresh for public records — [CFPB](https://www.consumerfinance.gov/about-us/blog/removal-public-records-has-little-effect-consumers-credit-scores).
- CFPB's (now withdrawn) position that name-only matching is not reasonable under 1681e(b) —
  [NCLC](https://library.nclc.org/companion-material/fair-credit-reporting-name-only-matching-procedures-86-fed-reg-62468-nov-10-2021).
- CRA user identification and purpose certification (1681e(a)) — [15 U.S.C. 1681e](https://www.law.cornell.edu/uscode/text/15/1681e).
- DROP: retrieve and process deletion lists every 45 days by hashing and matching own records —
  [CalPrivacy](https://privacy.ca.gov/drop-for-data-brokers/process-drop-requests/).
- Daniel's Law / Wisconsin 757.07 takedown clocks of 10 (business) days — [Lawsignals](https://lawsignals.com/data-privacy/data-brokers-laws);
  [Wis. Stat. 757.07](https://law.justia.com/codes/wisconsin/chapter-757/section-757-07/).
- DPPA resellers must keep records of each recipient and purpose for 5 years — [18 U.S.C. 2721(c)](https://www.law.cornell.edu/uscode/text/18/2721).
- Florida voter extract already excludes Address Confidentiality Program participants and exempt
  persons; prior repo guidance: do not re-identify them from property records —
  [Voter file access by state.md](/home/user/equity/reports/Voter%20file%20access%20by%20state.md).

### Inferences — consolidated risk register (severity is for INTERNAL use, no resale, no consumer reports)

| # | Risk | Law / practice | Where | Internal severity | Escalates to High if | Mitigation for the repo |
|---|---|---|---|---|---|---|
| R1 | Becoming a CRA / output is a "consumer report" | FCRA 1681a(d),(f); 1681b; 1681e(b) | Federal, all 51 | **Low** | Any output furnished to a third party for credit, insurance, employment, housing or other 1681b use; any sale/license | `use_purpose` enum required on every query/export (`own_judgment_enforcement`, `acquisition_diligence`); hard-block exports to non-operator recipients; a written "no consumer reports" policy; CI test that export paths require purpose |
| R2 | FCRA accuracy (if R1 ever triggers) | 1681e(b); name-only AO (withdrawn 2025, NCLC says still valid) | Federal | Low (now) | As R1 | Never let name-only / name+ZIP match drive action; require ≥2 independent identifiers; record match rule + evidence per decision |
| R3 | Operator is an FDCPA debt collector | 1692a(6) principal-purpose prong; *Henson* | Federal | **Low** (analysis only); **Medium–High** if buying consumer judgments in volume and contacting debtors | Volume consumer-judgment purchases + outreach | Tag each debt kind `fdcpa_consumer_debt`; outreach only through licensed counsel/collector; keep database out of contact tooling |
| R4 | Reg F communication and third-party contact violations | 12 CFR 1006.6, .10, .14, .26, .34; 1692b/1692c(b) | Federal | Low (no contact) | Any contact with relatives, co-owners, LLC officers, neighbors found via graph | Mark non-debtor parties (co-owners, officers, household) `do_not_contact_re_debt`; suppress time-barred/expired judgments from action outputs |
| R5 | Collection-agency / debt-buyer licensing | CA DCLA; NYC DCWP; IL 205 ILCS 740; other state licensing | CA, NYC, IL + other licensing states (not fully enumerated) | Medium | Collecting from residents of licensing jurisdictions | Store debtor state/city; per-jurisdiction `license_required` config (owner fills, nulls block action like `sol.yaml`) **[LAWYER]** |
| R6 | Judgment-assignee formalities | NY CPLR 5019(c); CA assignment acknowledgment (not verified) | NY, CA, others | Medium | Enforcing purchased judgments | Track assignment filing status per judgment; block enforcement flag until filed |
| R7 | DPPA | 18 USC 2721–2724; *Maracich* | Federal, all 51 | **Low** | DMV-derived data enters, or used for solicitation | Source-kind guard; DPPA tag; never route DMV data to outreach; keep 5-year use log if any DMV data |
| R8 | Voter-file use bans | State election codes (35 closed jurisdictions) | 35 closed; 6 conditional (ID, IN, NJ, RI, SC, TX) | High in closed states; Low–Medium in open | Any voter-derived data from a closed state; voter fields feeding mail in conditional states | Load only from open/conditional states (already researched); field-level `voter_derived` taint that blocks contact exports; purge rule for CT/AL-type retroactive bans |
| R9 | Daniel's Law and judge/official privacy laws | N.J.S.A. 56:8-166.1 (strict for actual damages, Aug. 2026); Wis. 757.07; RI 2025; TX HB 5081; MD; IL Judicial Privacy Act; federal Anderl Act | NJ (highest), WI, RI, TX, MD, IL, federal judges everywhere; growing list | **Medium** | Any disclosure of a covered address to third parties; ignoring a notice | `protected_person` suppression table; intake for takedown notices with a 10-business-day SLA and audit log; never re-identify NJ redacted owners or FL ACP participants from other sources; addresses of protected persons excluded from all exports |
| R10 | California Delete Act / DROP; CCPA | Cal. Civ. Code 1798.99.80 et seq.; 1798.140 | CA residents | **Low** (no sale) | Any sale/license/value-sharing of data or match output | Contract and policy bar on sale; if ever crossed: register, DROP pull every ≤45 days, hash-match deletion incl. derived inferences |
| R11 | Texas data broker registration | Tex. Bus. & Com. Code ch. 509 as amended by SB 2121 (2025) | TX | **Medium** (definition no longer needs sale; revenue test) | Revenue tied to processing data of >50,000 Texans | Get a read **[LAWYER]**; consider $300 registration; publish TDPSA rights page if registered |
| R12 | VT / OR registration | 9 V.S.A. 2430 (Act 138, 2026); ORS 646A.593 | VT, OR | Low | Sale/licensing | Same as R10 |
| R13 | CFAA / state computer-crime / anti-circumvention | *Van Buren*; *hiQ*; Cal. Penal Code 502 (not researched) | Federal + states | **Low** (public, no-login) | CAPTCHA solving, block evasion, credential use, gate bypass | Keep `http.py` rules; add hard stop on CAPTCHA/login/403-with-notice → `access_blocked`; no proxy rotation |
| R14 | Terms of service / data-license breach | Contract law; *Meta v. Bright Data*; county license terms | County-specific (e.g., Genesee MI, Maricopa AZ, TN layer, PACER) | Medium | Clicked-through or signed terms; redistribution | Store terms snapshot + acceptance mode per source; enforce `no_redistribution` at export; do not load sources marked "internal government use only" without written authorization |
| R15 | Commercial-use list statutes | WA RCW 42.56.070(9); IN IC 5-14-3-3(f); AZ ARS 39-121.03; MT MCA 2-6-1017 | WA, IN, AZ, MT (+ others not surveyed) | Medium | Name/address lists used for mailing or sold | Keep restriction tags; block tagged fields from any mail/contact export; resolve WA/IN "commercial purpose" **[LAWYER]** |
| R16 | Wrong-person enforcement (false match) | Abuse of process, wrongful levy, slander of title, FDCPA/UDAP (if collector) | All 51 | **High** | — | Action gate: two independent identifiers + human sign-off; Sr/Jr and same-address-different-generation rule; unit-level check for multi-unit parcels; LLC ≠ officer unless veil-piercing basis |
| R17 | Stale status (sold, satisfied, released, vacated) | Practice; NCAP 90-day refresh | All 51 | **High** | — | `last_verified_at` per lien/judgment and ownership; require re-verification ≤30–90 days before action; ingest satisfactions/releases as first-class records; treat "no release found" as unknown, not open |
| R18 | Bankruptcy stay / discharge | 11 USC 362(a),(k); 524; 522(f); *Taggart* | Federal, all 51 | **High** | — | Mandatory fresh bankruptcy check at action time (not just RSS); `bankruptcy_status` blocks action while open; post-discharge check for personal liability vs in rem lien; 522(f) avoidance flag |
| R19 | Expired judgments / SOL | State codes (e.g., CCP 683.020; CPLR 5203, 211) | All 51, varies | **High** | — | Keep null-blocks in `sol.yaml`; compute `enforceable_until`/`lien_expires_on`; ingest renewals |
| R20 | Homestead / exemptions | State constitutions/statutes (FL, TX unlimited; WV $5k/$35k) | All 51, varies | Medium–High | — | Subtract exemptions in equity math; `homestead_flag` from roll; state exemption table (owner fills) |
| R21 | Deceased debtors | FTC 2011 policy statement; probate law | All 51 | Medium | — | Death flag "check before acting" (proposal exists); route to probate; no contact with relatives except as FTC statement allows |
| R22 | PII security and breach notice | 50 states + DC breach laws; CA SB 446 30-day | All 51 | Medium | Holding SSN/DL/DOB from any source | Encrypt derived files at rest; least-privilege access; no SSNs/DL numbers stored; incident runbook keyed to state deadlines |
| R23 | Retention/over-collection | Privacy-law minimization norms; Delete Act | All | Low–Medium | Becoming a broker | Retention policy per table (e.g., purge unmatched person rows after N months; keep provenance hashes); delete on request |

Additional recommended code-level controls (cross-cutting):
1. An **action-eligibility view** in SQL that a judgment/lien+owner pair must pass: strong match
   rule, `last_verified_at` fresh, no open bankruptcy, not expired, not homestead-protected beyond
   equity, not deceased-flagged, not `protected_person`, debt kind and jurisdiction licensing
   known. Golden tests for each block (CODEOWNERS-protected like `tests/golden/`).
2. A **suppression table** (`protected_person`, `do_not_contact`, `deletion_request`) applied by
   every export, with intake timestamps and SLA monitoring (10 business days Daniel's Law/WI;
   45 days DROP if applicable).
3. **Taint propagation**: field-level source restriction tags (voter-derived, DMV-derived,
   no-commercial-list, no-redistribution) carried through joins so derived rows inherit them.
4. **Purpose and access logging** on every query/export (user, purpose, records touched).
5. **Retention** rules and encryption for `config/private/` and derived parquet that "names
   people."
6. A **legal-read register** (extend `reports/Legal reads needed.md`) with the [LAWYER] items here.

Items needing a lawyer, consolidated: Texas SB 2121 applicability; whether any internal
sharing (contractor, co-investor, process server) is a "disclosure" under Daniel's Law or a
"sale" under CCPA/Delete Act; FDCPA principal-purpose status and state/city licensing for
purchased judgments (CA DCLA, NYC DCWP, IL 205 ILCS 740, others); whether non-consumer debt
kinds (tax, code enforcement) fall outside FDCPA in each state; WA/IN/AZ "commercial purpose"
readings; assignment formalities per state; permissible purpose for any credit-header use.

### Gaps
- No primary source located that describes a comparable *judgment-buyer* firm's internal
  matching/review controls; comparisons above are drawn from CRA/NCAP, CFPB guidance and data
  broker laws.
- Licensing states beyond CA, NYC and IL were not enumerated with primary sources.
- Severity ratings are analytical judgments for internal use, not sourced facts.
