# State rule tables: Mountain states (CO, ID, MT, UT, WY, NM)

Research notes for the draft fragments of `config/state_rules_proposed.yaml` (26 rule keys per state). All sources were accessed on 2026-12-05. Nothing here is approved: every rule has `approved_by: null` and waits for the buyer.

Every `quote` in the fragments was checked by script against the text fetched or downloaded in this session, after whitespace and quote-mark normalization.

## Summary

| State | High | Medium | Low | Null values | Main source |
|---|---|---|---|---|---|
| CO | 15 | 6 | 5 | 5 | Official C.R.S. 2026 title PDFs |
| ID | 16 | 6 | 4 | 5 | legislature.idaho.gov |
| MT | 12 | 9 | 5 | 6 | mca.legmt.gov (MCA 2025) |
| UT | 15 | 9 | 2 | 2 | le.utah.gov (current versions, some amended 2026) |
| WY | 14 | 7 | 5 | 5 | wyoleg.gov title PDFs (dated 2026-10-14) |
| NM | 11 | 9 | 6 | 6 | lawserver.com mirror, "Current as of: 2024" (the official host blocked automated reads) |

## Colorado

**Sources read**
- Official C.R.S. 2026 title PDFs for titles 5, 7, 13, 38 and 39, from https://olls.info/crs/crs2026-title-NN.pdf. They are linked from https://content.leg.colorado.gov/index.php/agencies/office-legislative-legal-services/2026-crs-titles-download and are current through the 2026 Second Regular Session.
- Sections read: 13-52-102 (lien, 6-year lien, 20-year execution); 13-52-104 (federal transcript); 13-54-102(1)(d) (burial sites); 13-80-118; 13-81-103; 5-12-102; 5-12-106; 5-16-103 (debt buyer); 38-22-110; 38-31-101; 38-31-201; 38-33.3-316; 38-38-111; 38-39-201; 38-41-201, -202 and -205; 39-11.5-112 (SB 26-144, effective 2026-06-01); 7-50-101 and -106.
- I first read 13-52-102, 5-12-102, 5-12-106, 13-80-118 and 38-41-201/202/205 on colorado.public.law, which mirrors the official 2024 PDF. I then checked every quote against the 2026 official text.

**Not reached**
- C.R.C.P. 54(h), the court rule on revival, was not read.
- The Denver Revised Municipal Code was not read directly. Searches found only lien provisions.
- law.justia.com and codes.findlaw.com return 403.

**Open questions for the approver**
- Revival deadline. `sol_proposed` says "revivable within 20 yrs", but the statute only says execution may issue within 20 years "unless revived". Is the rule-54(h) timing what applies?
- Does recording a revived transcript keep the original priority? 13-52-102(2)(c)(II) speaks of continuing "the lien of the original judgment and the priority thereof" only in the clause on county mergers.
- Does 13-80-118 (absence from the state) extend the execution and lien periods in 13-52-102?
- The tax-sale surplus rule changed on 2026-06-01 (art. 11.5 repealed and re-enacted). Earlier treasurer's-deed sales follow prior law, which was not read.

## Idaho

**Sources read**, all on https://legislature.idaho.gov/statutesrules/idstat/:
- Judgments and execution: 10-1110, 10-1111, 11-101, 11-603, 5-215, 5-229, 5-214A.
- Interest and liens: 28-22-104, 45-201 (UFLRA scope), 45-510, 45-1507.
- Property and exemptions: 31-808, 32-906, 55-104, 55-1003, 55-1004, 55-1518.

**Not reached or not researched**
- Corporation sole and religious-corporation sections: web search only.
- Rules for reaching community property for one spouse's debt (32-912 and case law).
- Deed-of-trust limitation periods.
- Boise ordinances.

**Open questions**
- 10-1110 now says the lien "continues ten (10) years from the date of the judgment". Earlier repo notes say "from recording". I recorded the statute's wording and added a `disagreement` field.
- 10-1111 keeps "the priority of collection". Does that mean lien rank against intervening buyers?
- Under 10-1110, "unless ... stayed upon an appeal": does a stay suspend the lien or end it?
- `exemptions_proposed` has declaration_required: null. The statute makes the exemption automatic once the home is occupied, and requires a recorded declaration only for unoccupied land. I set the value to false and added a `disagreement`.

## Montana

**Sources read**, all MCA 2025 on https://mca.legmt.gov/bills/mca/ (archive.legmt.gov redirects there):
- Judgments, liens and execution: 25-9-205, 25-9-301, 25-9-302, 25-9-303, 25-13-101, 25-13-608.
- Limitations: 27-2-201, 27-2-401, 27-2-402, 27-2-404, 27-2-406.
- Property and homestead: 70-1-306, 70-1-307, 70-1-314, 70-23-607, 70-32-104, 70-32-105.
- Mortgages and liens: 71-1-210, 71-1-316, 71-3-562.
- Tax deeds: 15-18-221, 7-8-2306.

**Not reached or not researched**
- Department of Revenue rule setting the yearly homestead figure. $425,829 is 350,000 × 1.04^5.
- Current text of 35-3-205 (corporation sole): web search only.
- 2025 bills HB 420 and SB 306.
- Billings ordinances.

**Open questions**
- No renewal statute was found; the only route is an action on the judgment within 10 years. Does a new judgment obtained that way create a fresh lien?
- 25-9-301 does not say what the 10-year lien runs from. 25-9-302 says "from the date of the entry of the judgment".
- Does the bankruptcy stay count as a "statutory prohibition" under 27-2-406?

## Utah

**Sources read**, the current versions on https://le.utah.gov/xcode/ (the page script names the current version file):
- Judgments and renewal: 78B-5-202 (amended 2026, ch. 38), 78B-2-311 and 78B-6-1802/1804 (both 2025, ch. 493).
- Interest and limitations: 15-1-4 (2026), 78B-2-104, 78B-2-105.
- Exemptions: 78B-5-503, 78B-5-504, 78B-5-505.
- Property: 57-1-5, 57-1-29, 57-1-34, 57-8a-301, 57-8-44.
- Liens and tax sales: 38-1a-701, 38-5-1 (federal judgments), 38-6-1, 59-2-1351.1.

**Not reached or not researched**
- 78B-5-201 (debtor information statement).
- 78B-6-1803 (renewal by action).
- The homestead CPI adjustment provision.
- Corporation-sole chapter.
- Salt Lake City code: search snippets only.

**Open questions**
- "Maintains the priority of collection": same question as Idaho.
- Does "unless enforcement of the judgment is stayed in accordance with law" (202(1)(a)) suspend the 8 years during a bankruptcy?
- The interest rule has a separate 10%-plus-federal-rate rule for judgments under $10,000 for goods and services. `sol_proposed` does not mention it.

## Wyoming

**Sources read**
- Official title PDFs from https://wyoleg.gov/statutes/compress/title01.pdf, title17.pdf, title29.pdf, title34.pdf and title39.pdf (PDF creation date 2026-10-14).
- Sections read: 1-3-114 and 1-3-116; 1-15-502; 1-16-102 and 1-16-502 to -504; 1-17-301 to -307; 1-20-101 to -106; 1-32-310 and -311; 17-8-101 et seq.; 29-2-109; 34-1-140; 34-4-113; 34-14-202; 34-20 (condominium act); 39-13-108.

**Not reached or not researched**
- The Wyoming Supreme Court opinions on tenancy by the entirety (Amick v. Elwood 1957, Terry v. Hensen 1956). These are search summaries only; the reporter citations were not verified.
- Old-mortgage expiry.
- Cheyenne ordinances.

**Open questions**
- Tax deeds: no provision returning a surplus to the former owner was found in 39-13-108. Should this be flagged under Tyler v. Hennepin County?
- A revived lien "shall operate from" the revival motion or order (1-16-502). How does that affect encumbrances recorded while the judgment was dormant?
- Does 1-3-116 (absence from the state) extend the 5-year dormancy period or the 10-year revival period?

## New Mexico

**Sources read**
- lawserver.com mirror ("Current as of: 2024"), at https://www.lawserver.com/law/state/new-mexico/nm-statutes/new_mexico_statutes_<section>. Sections read:
  - Judgments and limitations: 39-1-6, 39-1-6.1, 39-1-6.2, 39-1-7, 39-1-20; 37-1-2, 37-1-9 to 37-1-12, 37-1-20.
  - Interest, exemptions and property: 56-8-4; 42-10-9, 42-10-10; 40-3-8.
  - Liens: 47-7C-16, 47-16-6, 48-2-10, 48-1-1, 48-1-2.
  - Tax sales and federal judgments: 7-38-71, 14-9-9.
- 2007 S.B. 892 on nmlegis.gov (https://www.nmlegis.gov/sessions/07%20regular/bills/senate/SB0892.html). It shows the 39-1-6 wording and a proposed bankruptcy-tolling clause for 37-1-2 that is not in the current text.

**Not reached**
- nmonesource.com, the official NMSA host, returns 403, including robots.txt.
- law.justia.com and codes.findlaw.com return 403.
- newmexico.public.law did not resolve.
- So no NM text was read on an official site. High-confidence rows rely on the lawserver verbatim mirror, as the brief allows.

**Not researched**
- Judicial foreclosure surplus.
- Religious-property rules.
- Assignment of judgments.
- Albuquerque code: search snippets only.

**Open questions**
- 39-1-6 gives no lien term apart from "Judgment shall be enforced for not more than fourteen years thereof". I set judgment_lien_years to 14 from the judgment date at medium confidence.
- How do 37-1-9 (absence, which expressly covers time after entry of judgment) and 37-1-12 (stays) interact with the 14-year cap in 37-1-2 ("and not afterward"; revival cannot go past 14 years)?
- Does failing to issue execution within 7 years (39-1-20) affect the lien?

## The three new keys across the six states

- **federal_judgment_lien.** Every state has a statute:
  - CO: 13-52-104, recorded with the county clerk and recorder.
  - ID: 10-1110, the same statute as state judgments, recorded with the county recorder.
  - MT: 25-9-303, filed with the district court clerk in each county.
  - UT: 38-5-1, transcript filed with the state district court clerk, and the lien arises when recorded with the county recorder.
  - WY: 1-17-305, filed with the county clerk (plus the district court clerk in other counties).
  - NM: 14-9-9, filed with the county clerk.

  The UFLRA-type statutes I read cover federal tax liens and "other federal liens", not judgments: ID 45-201, UT 38-6-1, NM 48-1-1. I did not check CO, MT or WY.
- **religious_property_enforcement.** No state has a rule like New York Religious Corporations Law § 12. Burial-plot exemptions exist in CO, ID, MT, UT and WY. Wyoming 1-32-310 allows a court-ordered sale of abandoned religious-use land on a citizen's petition, which is not a creditor remedy.
- **admin_judgment_assignment.** I found no statute or ordinance on assigning or selling administrative judgments in any of the six states. The city code findings (Denver, Salt Lake City, Albuquerque) come only from search snippets.
