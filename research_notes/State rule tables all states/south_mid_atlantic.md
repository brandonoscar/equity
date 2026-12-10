# State rule tables: South and Mid-Atlantic (AR, MS, VA, MD, DE, DC)

These are research notes for the draft fragments of the state judgment-enforcement rule table. Each state has 26 rule keys. The fragments are drafts for the buyer to approve, and every `approved_by` is null. All sources were accessed on 2026-12-05.

Quotes were checked by script against the page text saved in this session, with whitespace normalized. Where a site uses curly apostrophes (’), the quote keeps them.

Confidence counts per state (out of 26 rules):

| State | high | medium | low | null value | Main source |
|---|---|---|---|---|---|
| AR | 0 | 15 | 11 | 7 | getpocketlaw.com mirror (undated), checked against FindLaw "current as of March 28, 2024" |
| MS | 0 | 17 | 9 | 5 | getpocketlaw.com mirror (undated), checked against FindLaw "current as of January 01, 2025" |
| VA | 17 | 6 | 3 | 4 | law.lis.virginia.gov (official) |
| MD | 9 | 12 | 5 | 6 | mgaleg.maryland.gov (official); Maryland Rules via a mirror |
| DE | 8 | 10 | 8 | 8 | delcode.delaware.gov (official) |
| DC | 14 | 6 | 6 | 7 | code.dccouncil.gov (official) |

**Why no AR or MS row is high.** Both legislatures' official code sites are run through LexisNexis, and I did not use them in this pass. Justia and Casetext refused automated access. I read the text on getpocketlaw.com, which gives no currency date, and compared the main sections with FindLaw. FindLaw was reachable only through a fetch tool that returns short excerpts. That mirror is about a year (MS) or two years (AR) old. The Indiana rows in the repo were sourced the same way and graded medium, so these follow that precedent. Before approval, the buyer should check the sections against the official LexisNexis-hosted codes.

The rows on tenancy by the entirety, the rule for a creditor of one spouse, and community property were not researched again. They repeat `config/exemptions_proposed.yaml` or general knowledge.

## Sites not reached (all states)
- **Justia** (law.justia.com): 403 to curl.
- **casetext.com**: gone (410).
- **legalfix**: 429 (rate-limited).
- **FindLaw**: 403 to curl. It was reachable only through the WebFetch tool, which returns short excerpts (about 125 characters per quote).
- **Maryland Rules on govt.westlaw.com** (the official host): 403.
- No logins, CAPTCHAs or paywalls were used. law.lis.virginia.gov's robots.txt sets Crawl-delay: 10, and fetches there were spaced at 10 seconds.

## Arkansas (AR)

**Sources read.** All from getpocketlaw.com (`https://getpocketlaw.com/law/state_arkansas/section-<n>-...`), via curl:
- Judgments:
  - 16-65-103 to -122: lien in 16-65-117, interest in 16-65-114, transfer of a judgment in 16-65-120.
  - 16-65-202, 16-65-301 to -304.
  - 16-65-501 to -505: scire facias and revival.
  - 16-65-601 to -604.
- Limitations: 16-56-110 to -119. These include 16-56-114 (judgments, 10 years), 16-56-117 (death) and 16-56-119 (injunction).
- Exemptions: 16-66-101 to -119, 16-66-201 to -221 (homestead 16-66-210 and -212; graveyards 16-66-207), and 16-66-301 to -305.
- Property: 18-12-401 to -404, 18-12-601 to -609 (18-12-603 makes tenancy in common the default).
- Liens:
  - 18-44 (mechanics' liens; 18-44-119 gives 15 months).
  - 18-45 to 18-46.
  - 18-47-201 to -207 (federal lien registration).
  - 18-48.
- Foreclosure: 18-49-101 to -106 (judicial foreclosure and limitation), 18-50-101 to -117 (statutory foreclosure; surplus in 18-50-109).
- Tax sales: 26-37-201 to -214 and 26-37-301 to -316.

**FindLaw cross-checks** ("current as of March 28, 2024"): 16-56-114, 16-65-114, 16-65-117, 16-65-120, 16-65-501, 16-66-210, 18-44-119, 26-37-205.

**Not reached or not read:**
- 26-37-205 (tax-sale surplus): the PocketLaw page had no section text, so only FindLaw excerpts were read. The row is medium and the full text was not read.
- Ark. Const. art. 9 §§ 3-5 (homestead) was not read.
- Statutes on trustees of religious societies (18-11-201 et seq.) were not read.
- Horizontal property and property owners' association lien statutes were not read.
- Arkansas Rules of Appellate Procedure (supersedeas) were not read.
- No search for Arkansas administrative-judgment assignment.

**Open questions for the buyer:**
- **Interest (disagreement).** `sol_proposed.yaml` says "10% cap or rule rate (16-65-114)". The text read sets the Federal Reserve primary credit rate on the judgment date plus 2%, or the contract rate if that is greater. It caps the rate at the Amendment 89 maximum. The statute has no 10% figure.
- **Homestead (disagreement).** `exemptions_proposed.yaml` says "No $ cap". 16-66-210(c) states a $2,500 value limit, but never reduces the homestead below 80 acres (rural) or ¼ acre (urban), "without regard to value". So it is unlimited in value only up to that acreage floor; between the floor and 160 acres or 1 acre, value above $2,500 may be reachable. How should the model treat this?
  - The homestead also blocks the judgment lien from attaching, not just the execution sale (16-66-210(b)), for married persons and heads of family only. This matches `homestead_blocks_lien: true`.
- **Tolling.** 16-65-117(d)(1)(B) says nothing that tolls or renews the 16-56-114 action period extends the lien. The lien is a hard 10 years unless revived by scire facias.
- **Priority on revival.** 16-65-501(e) relates the revived lien back to the day the scire facias issued. Is priority continuous from the original filing if the writ issues before the 10 years end? The row is low.
- **Other counties.** For revival to work there, 16-65-501(g) requires a notice recorded in that county's real property records before the judgment expires.

## Mississippi (MS)

**Sources read.** All from getpocketlaw.com (`https://getpocketlaw.com/law/state_mississippi/section-<n>-...`), via curl:
- Judgments:
  - 11-7-181 to -219: judgment roll and lien (11-7-189, -191, -195, -197).
  - 11-9-129: justice court judgments.
- Limitations: 15-1-21 to -29 and 15-1-41 to -69. These include 15-1-43 (7 years plus Notice of Renewal), 15-1-47 (lien limit, supersedeas), 15-1-25, -55, -57 and -63.
- Tax sales: 27-41-73 to -79 (surplus in 27-41-77) and 27-45-1 to -29.
- Interest: 75-17-1 and 75-17-7.
- Religious societies: 79-11-11 to -59 (79-11-31 and -33).
- Homestead: 85-3-1 to -52 (85-3-21, -27, -29, -31 and -52).
- Liens:
  - 85-7-131 to -157.
  - 85-7-401 to -429 (construction liens; 85-7-405 and -421).
  - 85-8-1 to -15 (federal lien registration).
- Property and foreclosure: 89-1-5 to -59 (89-1-7 tenancy by the entirety; 89-1-55 sale procedure).
- Condominiums: 89-9-11 to -37 (lien in 89-9-21).

**FindLaw cross-checks** ("current as of January 01, 2025"): 11-7-191, 11-9-129, 15-1-43, 15-1-47, 27-41-73, 27-41-77, 75-17-7, 85-3-21, 85-7-421.

**Not reached or not read:**
- No foreclosure-surplus statute was found.
- Non-condominium HOA lien law was not read.
- Probate claim deadlines were not read.
- Mississippi administrative-judgment assignment was not researched.
- Amendments after 2025-01-01 were not checked.

**Open questions for the buyer:**
- **Disagreements.** None found against `sol_proposed.yaml` or `exemptions_proposed.yaml`; the 7 years, $75,000 and judge-set interest all match.
- **Federal judgments.** Under 11-7-197, a federal judgment, and a Supreme Court or chancery judgment, is a lien even in the county of rendition only after an abstract is enrolled. Circuit court judgments lien "from the rendition" once enrolled (11-7-191).
- **Bankruptcy and absence.** Does the bankruptcy automatic stay toll the 7 years under 15-1-57 ("restrained or enjoined by the order ... of any court in this state") or 15-1-47 ("other process")? Does absence from the state (15-1-63) extend the lien against third parties?
- **Tax-sale surplus.** 27-41-77 lets the county keep it if the owner does not ask within 2 years after redemption ends, and in every case where the land is redeemed. This may be exposed under *Tyler v. Hennepin County* (2023).
- **Judgment assignment.** There is no statutory recording procedure. The enrolled lien runs to the creditor's "representatives or assigns", and the renewal notice names the "Current holder".

## Virginia (VA)

**Sources read** (law.lis.virginia.gov, official):
- 8.01-251: limitations and extensions, including 2026 c. 848.
- 8.01-229, 8.01-241, 8.01-446, 8.01-452 (assignment), 8.01-458.
- 6.2-302: interest.
- 34-4 and 34-6: homestead.
- 43-17: mechanics' liens.
- 55.1-136: tenancy by the entirety. 55.1-324: residue of a trustee's sale. 55.1-1966 and 55.1-1833: association liens.
- 57-15: church property. 58.1-3967: tax-sale surplus.

**Not reached:** nothing blocked; FindLaw was used only to check currency.

**Open questions for the buyer:**
- **Disagreement on renewal.** Under 8.01-251(F) as amended by 2026 c. 848, a General District Court judgment entered on or after 2026-07-01 and bought by a debt buyer keeps the 10-year GDC limit. This applies even if the judgment is docketed in circuit court. `sol_proposed.yaml` does not show this.
- **Bankruptcy tolling.** 8.01-251(D) refers to tolling under 8.01-230 et seq., not 8.01-229. Confirm which tolling provisions, including bankruptcy, apply to the 20-year period.
- **Church property.** 57-15 requires court leave for church trustees to sell or encumber. Does it limit a creditor's execution sale against church property?
- **Tax-sale surplus.** Forfeiture of unclaimed surplus after 2 years (58.1-3967) may be exposed under *Tyler* (2023).

## Maryland (MD)

**Sources read:**
- mgaleg.maryland.gov (official):
  - Cts. & Jud. Proc. 11-402 (lien), 5-102 (12 years), 11-107 (interest), 11-504 (exemptions).
  - Real Prop. 7-106, 11B-117 and 9-109.
  - Tax-Prop. 14-818 and 14-819.
  - Corps. & Ass'ns 5-306.
- Baltimore City Code art. 1 § 40-11, on codes.baltimorecity.gov.
- Maryland Rules 2-621, 2-623, 2-624, 2-625 and 3-625, on the rulesofcivilprocedure.com mirror ("Last verified July 13, 2026"). These rows are medium.

**Not reached:** the official Maryland Rules on govt.westlaw.com returned 403.

**Open questions for the buyer:**
- **One-renewal rule (disagreement on renewal).** A Rules Committee proposal (minutes 2025-06-26; 227th Report) would allow only one 12-year renewal for judgments entered after the change. Was it adopted, and when does it take effect?
- **Homestead (disagreement).** `exemptions_proposed.yaml` says "$31,575 in bankruptcy". The current 11-504(f)(1)(ii) text read says the owner-occupied residence exemption in bankruptcy "may not exceed $125,000 for an individual", adjusted for CPI from fiscal year 2028. The $6,000 figure for judgment creditors is unchanged.
- **Baltimore City.** The Environmental Control Board lien under art. 1 § 40-11 is a local, administrative-judgment-style lien. Do other counties have equivalents?

## Delaware (DE)

**Sources read** (delcode.delaware.gov, official):
- 10 Del. C. ch. 47, subchapters I, II and IV:
  - Lien, renewal and revival: 4702, 4707, 4711 to 4715.
  - Federal judgments: 4736.
- 10 Del. C. ch. 49, subchapters I, XI and XII:
  - Exemptions: 4902, 4903 and 4914.
  - Execution within 5 years: 5072 and 5073.
  - Mortgage surplus: 5067.
- 6 Del. C. ch. 23: interest.
- 9 Del. C. ch. 87, subchapter IV: tax-sale surplus (8779).
- 25 Del. C. ch. 27, subchapter II (mechanics' liens) and ch. 81 (81-316, association lien).
- 27 Del. C. ch. 1: religious corporations (110).

**Not reached:** nothing blocked. Not read:
- Transfer statutes for Court of Common Pleas and justice-of-the-peace judgments.
- Testatum process to other counties (4757).
- Case law on the presumption of payment.

**Open questions for the buyer:**
- **Federal judgments.** Is a federal judgment a lien in its home county (New Castle) without a transcript? 4736 addresses only other counties.
- **Enforceable term.** There is no outer limit on the judgment itself: execution issues freely for 5 years, then needs scire facias; the lien runs 10 years. Should `judgment_enforceable_years` stay null?
- **Church property.** 27 Del. C. 110 lets religious corporations encumber "at pleasure", and 4902(a) exempts a church pew and burial lot. No court-approval rule was found.

## District of Columbia (DC)

**Sources read** (code.dccouncil.gov, official):
- 15-101, 15-102, 15-103: lien, duration, revival.
- 15-501: exemptions.
- 28-3302: interest.
- 40-303.13: federal liens.
- 42-516 and 42-1903.13: condominium lien.
- 43-111: cemetery property.
- 47-1382.01: tax-sale equity.
- 2-1802.03: OAH orders and liens.

**Not reached:** nothing blocked.

**Open questions for the buyer:**
- **Child support.** 15-101(a-1) on child-support judgments was added by D.C. Law 26-189, effective 2026-10-02. Confirm it is in force.
- **Medical-debt revival bar.** 15-103(b) bars revival of medical-debt judgments, but the provision is subject to a budget contingency and is not yet in effect. Track it.
- **Bankruptcy.** Does the automatic stay count as an "order" suspending enforcement for tolling? This is not settled.
- **Administrative judgments.** OAH and agency judgments: 2-1802.03(h) and (i) give OAH orders judgment and lien effect, and let the Mayor contract with collectors. No statute was found on assigning such judgments to private buyers. `admin_judgment_assignment` is null.
- **Tax-sale surplus.** 47-1382.01 gives an equity-distribution path only for owner-occupied property. Non-owner-occupied property may be exposed under *Tyler*.
