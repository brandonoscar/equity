# State rule tables: drafts for the buyer's approval

**Status: draft. Nothing on this page is applied.** These are proposed rules, researched on 2026-12-02, for the buyer (the legal decision-maker) to check, correct and approve. No code reads them. A rule is used only after the buyer approves it and it is copied into a confirmed table; until then every rule keeps `approved_by: null` in `config/state_rules_proposed.yaml`, and a test fails if any is set there.

How to review: mark each row in the last column (OK, or the corrected value and citation). Rows marked **unknown** were not found; rows marked *Sources disagree* need a decision.

Confidence: **high** = statute text read (official site, or a verbatim copy that names the official source); **medium** = secondary source, or statute text from an older copy (dated in the note); **low** = unclear or not verified. Lien method codes: D = docketing by the court clerk, R = recording in the land records, C = certificate filed with the court clerk (Ohio), E = recorded execution only, X = no general judgment lien.

Source data: `config/state_rules_proposed.yaml` (this page is generated from it). Homestead amounts repeat `config/exemptions_proposed.yaml`; the one-line 51-state summary stays in `config/sol_proposed.yaml`.

## Federal rules (all states)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Federal tax lien refiling | Notice of federal tax lien must be refiled within the 1-year window ending 30 days after 10 years from assessment, then every 10 years; otherwise the notice lapses | [26 U.S.C. 6323(g)(3)](https://www.law.cornell.edu/uscode/text/26/6323) | high | |
| Federal tax collection period (years) | 10 (from assessment) | [26 U.S.C. 6502(a)(1)](https://www.law.cornell.edu/uscode/text/26/6502) | high | |
| Bankruptcy stay extension (11 U.S.C. 108(c)) | A deadline for commencing or continuing a civil action on a claim against the debtor that had not expired at the petition date runs until the later of its end or 30 days after notice that the stay ended | [11 U.S.C. 108(c)](https://www.law.cornell.edu/uscode/text/11/108) | high | |

- **Federal tax lien refiling.** Text: “the one-year period ending 30 days after the expiration of 10 years after the date of the assessment of the tax”
- **Federal tax collection period (years).** Text: “within 10 years after the assessment of the tax” Note: Extended by installment agreements and other suspensions listed in 6502 and 6503 (not tabulated here).
- **Bankruptcy stay extension (11 U.S.C. 108(c)).** Text: “such period does not expire until the later of— (1) the end of such period, including any suspension of such period occurring on or after the commencement of the case; or (2) 30 days after notice of the termination or expiration of the stay” Note: Whether 108(c) also extends a judgment-lien duration or renewal deadline (as opposed to an action) is decided case by case; state rows below record what each state statute says.

## Florida (FL)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [Fla. Stat. 55.10(1)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0055/Sections/0055.10.html) | high | |
| How the lien is created | Certified copy recorded in the county Official Records (clerk), containing the lienholder's address or with a simultaneous address affidavit; no lien without the address | [Fla. Stat. 55.10(1)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0055/Sections/0055.10.html) | high | |
| Lien duration (years) | 10 (from recording; 7 years instead if first recorded 1987-07-01 to 1994-06-30) | [Fla. Stat. 55.10(1), (3); 55.081](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0055/Sections/0055.10.html) | high | |
| Judgment enforceable (years) | 20 (from entry) | [Fla. Stat. 95.11(1); 55.081](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0095/Sections/0095.11.html) | high | |
| Renewal / revival | Lien extended 10 years by re-recording a certified copy plus a current-address affidavit before the lien (or extension) expires; capped at 20 years from entry | [Fla. Stat. 55.10(2), (3)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0055/Sections/0055.10.html) | high | |
| Renewal keeps priority | **unknown** | [Fla. Stat. 55.10(2)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0055/Sections/0055.10.html) | low | |
| Dormancy | **unknown** | — | low | |
| Post-judgment interest basis | Quarterly rate set by the Chief Financial Officer: 12-month average NY Fed discount rate + 400 basis points; contract rate if stated | [Fla. Stat. 55.03(1)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0055/Sections/0055.03.html) | high | |
| Pause: bankruptcy | Limitations statutes are not cut short: an action may be started within 30 days after the bankruptcy stay lifts, as in 11 U.S.C. 108(c) | [Fla. Stat. 95.051(1) (closing paragraph)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0095/Sections/0095.051.html) | high | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | Absence from the state tolls statutes of limitation (not 95.281), unless service or publication can still confer jurisdiction | [Fla. Stat. 95.051(1)(a)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0095/Sections/0095.051.html) | high | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Mortgage lien terminates 5 years after final maturity if ascertainable from the record; otherwise 20 years after the mortgage date unless re-recorded with the obligation; recorded extension agreements extend; nothing else does | [Fla. Stat. 95.281(1), (2), (4)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0095/Sections/0095.281.html) | high | |
| Tenancy by the entirety exists | yes | Beal Bank, SSB v. Almand & Assocs., 780 So. 2d 45 (Fla. 2001) | low | |
| TBE: creditor of one spouse | Cannot reach entireties property for one spouse's sole debt (shield) | Beal Bank, SSB v. Almand & Assocs., 780 So. 2d 45 (Fla. 2001) | low | |
| Community property state | no | [Fla. Stat. 736.1501-736.1512 (opt-in community property trusts only)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0700-0799/0736/Sections/0736.1503.html) | medium | |
| Homestead exemption | unlimited (acreage only: 1/2 acre in a municipality, 160 acres outside) | Fla. Const. art. X, s. 4 | medium | |
| Homestead declaration required | no | [Fla. Stat. 222.01(1)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0200-0299/0222/Sections/0222.01.html) | high | |
| HOA superpriority | No superpriority; a first mortgagee who takes title by foreclosure pays the lesser of 12 months of assessments or 1% of the original mortgage debt (safe harbor) | [Fla. Stat. 720.3085(2)(c); 718.116(1)(b) (condominiums)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0700-0799/0720/Sections/0720.3085.html) | high | |
| Mechanic's lien: suit deadline | 1 year after recording the claim of lien (or an amended claim showing a later final furnishing) | [Fla. Stat. 713.22(1)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0700-0799/0713/Sections/0713.22.html) | high | |
| Foreclosure surplus | Owner of record on the lis pendens date is presumed entitled after subordinate lienholders who claim in time; lienholders must claim before the clerk reports the surplus unclaimed (1 year after the sale); after that only the owner of record may claim | [Fla. Stat. 45.032(2), (3)(c); 45.031(1)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0000-0099/0045/Sections/0045.032.html) | high | |
| Tax-sale surplus | Clerk holds surplus 120 days from the surplus notice; lienholders and other interested persons must file a claim within 120 days or are barred; the property owner is not barred by the 120 days (funds later go to unclaimed property) | [Fla. Stat. 197.582(3), (5)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0100-0199/0197/Sections/0197.582.html) | high | |
| Judgment assignment | No statute found requiring an assignment of judgment to be recorded; an assignee collecting consumer debts must register as a consumer collection agency | [Fla. Stat. 559.553(1)](http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0500-0599/0559/Sections/0559.553.html) | medium | |

- **Lien method (D/R/C/E/X).** Text: “becomes a lien on real property in any county when a certified copy of it is recorded in the official records or judgment lien record of the county”
- **How the lien is created.** Text: “A judgment, order, or decree does not become a lien on real property unless the address of the person who has a lien as a result of such judgment, order, or decree is contained in the judgment, order, or decree or an affidavit with such address is simultaneously recorded”
- **Lien duration (years).** Text: “a lien in that county for an initial period of 10 years from the date of the recording” Note: Never beyond 20 years from entry of the judgment (55.081: 'no judgment ... shall be a lien upon real or personal property within the state after the expiration of 20 years from the date of the entry').
- **Judgment enforceable (years).** Text: “WITHIN TWENTY YEARS. — An action on a judgment or decree of a court of record in this state.”
- **Renewal / revival.** Text: “may be extended for an additional period of 10 years ... by rerecording a certified copy of the judgment, order, or decree prior to the expiration of the lien or the expiration of the extended lien and by simultaneously recording an affidavit with the current address”
- **Renewal keeps priority.** Text: “The extension shall be effective from the date the certified copy of the judgment, order, or decree is rerecorded.” Note: Statute does not say whether a timely extension keeps the original rank; the quoted sentence could be read either way. For the buyer.
- **Dormancy.** Note: No dormancy rule found in ch. 55; the limits are the 10-year lien (extendable) and 20 years from entry.
- **Post-judgment interest basis.** Text: “averaging the discount rate of the Federal Reserve Bank of New York for the preceding 12 months, then adding 400 basis points”
- **Pause: bankruptcy.** Text: “This section shall not be construed to limit the ability of any person to initiate an action within 30 days after the lifting of an automatic stay issued in a bankruptcy action as is provided in 11 U.S.C. s. 108(c).” Note: Applies to statutes of limitation (95.11(1)); 55.10 lien periods have no tolling clause.
- **Pause: appeal / supersedeas.** Note: No statute found tolling the 55.10 lien or 55.081 period during appeal; 95.051(2) says only listed reasons toll.
- **Pause: debtor absence.** Text: “The running of the time under any statute of limitations except ss. 95.281, 95.35, and 95.36 is tolled by: (a) Absence from the state of the person to be sued.” Note: Paragraphs (a)-(c) do not apply if service or service by publication can be made. Whether it extends the 55.081 lien limit is not stated.
- **Pause or effect: death.** Note: Not addressed in ch. 55 or 95.051 (probate claim deadlines are separate, not researched).
- **Old mortgages (expiry of record).** Text: “(a) If the final maturity of an obligation secured by a mortgage is ascertainable from the record of it, 5 years after the date of maturity. (b) If the final maturity ... is not ascertainable from the record of it, 20 years after the date of the mortgage”
- **Tenancy by the entirety exists.** Note: Case law, not read here; exemptions_proposed.yaml lists FL as Shield (Beal Bank 2001; Loumpos 2025).
- **TBE: creditor of one spouse.** Note: Case law, not read here.
- **Community property state.** Text: “An arrangement is a community property trust if one or both settlor spouses transfer property to a trust that: (1) Expressly declares that the trust is a community property trust” Note: Not a community property state; spouses may opt in for property placed in such a trust.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml (kind unlimited); constitution text not re-read here.
- **Homestead declaration required.** Text: “he or she may make a statement, in writing, containing a description of the real property ... claimed to be exempt” Note: Optional designation ('may'); 222.01 also lets a buyer or lender force a judgment creditor to sue within 45 days of notice.
- **HOA superpriority.** Text: “shall be the lesser of: 1. The parcel's unpaid common expenses and regular periodic or special assessments that accrued or came due during the 12 months immediately preceding the acquisition of title ... or 2. One percent of the original mortgage debt” Note: Safe harbor applies only if the association was joined in the foreclosure.
- **Mechanic's lien: suit deadline.** Text: “does not continue for a longer period than 1 year after the claim of lien has been recorded ... unless within that time an action to enforce the lien is commenced”
- **Foreclosure surplus.** Text: “There is established a rebuttable legal presumption that the owner of record on the date of the filing of a lis pendens is the person entitled to surplus funds after payment of subordinate lienholders who have timely filed a claim.” Note: 45.032(3)(c): 'One year after the sale, any surplus ... is presumed unclaimed'. Assignees must prove entitlement under 45.033.
- **Tax-sale surplus.** Text: “A person receiving the notice under subsection (2) has 120 days from the date of the notice to file a written claim with the clerk for the surplus proceeds.” Note: Senior liens are paid before the titleholder. Governmental liens: request within 120 days (197.582(7)).
- **Judgment assignment.** Text: “A person may not engage in business in this state as a consumer collection agency ... without first registering in accordance with this part” Note: Whether a judgment buyer is a 'consumer collection agency' depends on the definitions in 559.55 and exemptions in 559.553(3) (not read).

## Ohio (OH)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | C | [Ohio Rev. Code 2329.02](https://codes.ohio.gov/ohio-revised-code/section-2329.02) | high | |
| How the lien is created | Certificate of judgment filed with the clerk of the court of common pleas of each county (courts below common pleas use the same procedure); must state the debtor's last known non-PO-box address | [Ohio Rev. Code 2329.02(D); 2329.04](https://codes.ohio.gov/ohio-revised-code/section-2329.04) | high | |
| Lien duration (years) | 5 (from date of judgment or last renewal act (non-state judgments)) | [Ohio Rev. Code 2329.07(B)(1)](https://codes.ohio.gov/ohio-revised-code/section-2329.07) | high | |
| Judgment enforceable (years) | **unknown** | [Ohio Rev. Code 2329.07; 2325.18](https://codes.ohio.gov/ohio-revised-code/section-2329.07) | medium | |
| Renewal / revival | Each of these within 5 years renews: execution issued; certificate of judgment issued and filed; garnishment issued or continuing; proceeding in aid of execution. Dormant judgments: action to revive within 10 years of dormancy | [Ohio Rev. Code 2329.07(B)(1)(a)-(d); 2325.18(A)](https://codes.ohio.gov/ohio-revised-code/section-2325.18) | high | |
| Renewal keeps priority | **unknown** | — | low | |
| Dormancy | Dormant after 5 years without a renewal act (state: 10/15); no interest accrues while dormant if later revived | [Ohio Rev. Code 2329.07(B); 2325.18(B)](https://codes.ohio.gov/ohio-revised-code/section-2325.18) | high | |
| Post-judgment interest basis | Annual statutory rate determined under 5703.47 (Tax Commissioner), unless a written contract sets a rate | [Ohio Rev. Code 1343.03(A); 5703.47](https://codes.ohio.gov/ohio-revised-code/section-1343.03) | high | |
| Pause: bankruptcy | **unknown** | — | low | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Record of an unreleased mortgage gives no notice after 21 years from the mortgage date or 21 years after stated maturity, whichever is later; as to later good-faith purchasers and lenders the lien has expired; refiling with an affidavit restarts 21 years | [Ohio Rev. Code 5301.30](https://codes.ohio.gov/ohio-revised-code/section-5301.30) | high | |
| Tenancy by the entirety exists | no | [Ohio Rev. Code 5302.21(A)](https://codes.ohio.gov/ohio-revised-code/section-5302.21) | high | |
| TBE: creditor of one spouse | **unknown** | — | low | |
| Community property state | no | — | medium | |
| Homestead exemption | 182625 | [Ohio Rev. Code 2329.66(A)(1)(b), (B)](https://codes.ohio.gov/ohio-revised-code/section-2329.66) | medium | |
| Homestead declaration required | no | [Ohio Rev. Code 2329.66](https://codes.ohio.gov/ohio-revised-code/section-2329.66) | medium | |
| HOA superpriority | No superpriority found; a condominium association lien is effective when its certificate of lien is recorded | [Ohio Rev. Code 5311.18(A)(3)](https://codes.ohio.gov/ohio-revised-code/section-5311.18) | medium | |
| Mechanic's lien: suit deadline | Lien lasts 6 years after the affidavit is recorded unless suit is brought; an owner may serve a notice to commence suit, after which suit must start within 60 days or the lien is void | [Ohio Rev. Code 1311.13(C); 1311.11(B)](https://codes.ohio.gov/ohio-revised-code/section-1311.13) | high | |
| Foreclosure surplus | Officer delivers the balance to the clerk of the issuing court within 45 days after confirmation; the clerk then disburses under 2329.44(A)(1)-(2) | [Ohio Rev. Code 2329.44(A)](https://codes.ohio.gov/ohio-revised-code/section-2329.44) | medium | |
| Tax-sale surplus | Excess paid to the owner on demand within 3 years of receipt; otherwise forfeited to the delinquent tax fund or land bank fund | [Ohio Rev. Code 5721.20 (eff. 2025-04-03, H.B. 315)](https://codes.ohio.gov/ohio-revised-code/section-5721.20) | high | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “shall be a lien upon lands and tenements of each judgment debtor within any county of this state from the time there is filed in the office of the clerk of the court of common pleas of such county a certificate of such judgment” **Sources disagree:** sol_proposed.yaml codes OH as R/D; the statute makes the common pleas clerk (not the recorder) the filing office, code C as docs/sol_schema_proposal.md proposes.
- **How the lien is created.** Text: “may be made liens upon lands and tenements of a judgment debtor within any county of this state only in the manner provided in section 2329.02”
- **Lien duration (years).** Text: “A judgment that is not in favor of the state is dormant and shall not operate as a lien against the estate of the judgment debtor unless one of the following occurs within five years from the date of the judgment or any renewal of the judgment” Note: State judgments: 10 years, or 15 from the last execution (2329.07(B)(2)).
- **Judgment enforceable (years).** Note: No fixed outer limit: the judgment stays live while a qualifying act occurs every 5 years; once dormant it can be revived within 10 years (2325.18).
- **Renewal / revival.** Text: “An action to revive a judgment can only be brought within ten years from the time it became dormant”
- **Renewal keeps priority.** Note: Not addressed in 2329.02 or 2329.07; for the buyer.
- **Dormancy.** Text: “interest shall not accrue and shall not be computed from the date the judgment became dormant to the date the judgment is revived”
- **Post-judgment interest basis.** Text: “the creditor is entitled to interest at the rate per annum determined pursuant to section 5703.47 of the Revised Code, unless a written contract provides a different rate of interest”
- **Pause: bankruptcy.** Note: No Ohio provision found; see federal.bankruptcy_stay_extension.
- **Pause: appeal / supersedeas.** Note: Not addressed in 2329.07.
- **Pause: debtor absence.** Note: Not addressed in 2329.07; 2325.18 extends revival only for the creditor's minority, unsound mind or imprisonment.
- **Pause or effect: death.** Note: Revival against heirs is in ch. 2325 (not read).
- **Old mortgages (expiry of record).** Text: “As to subsequent bona fide purchasers, mortgagees, and other persons dealing with such land for value, the lien of such mortgage has expired.” Note: Registered (Torrens) land: parallel rule in 5309.47 (not read).
- **Tenancy by the entirety exists.** Text: “Sections 5302.17 to 5302.20 of the Revised Code do not affect deeds that were executed and recorded prior to the effective date of this section and that created a tenancy by the entireties” Note: Abolished for new deeds from 1985-04-04 (S.B. 201, 115th GA); TBE deeds recorded before then continue.
- **TBE: creditor of one spouse.** Note: Only pre-1985 TBE deeds; creditor rule for them not researched. Survivorship tenancy liens: 5302.20 (not read).
- **Community property state.** Note: Ohio is not a community property state (general knowledge, no source read).
- **Homestead exemption.** Text: “In the case of all other judgments and orders, the person's interest, not to exceed one hundred twenty-five thousand dollars, in one parcel or item of real or personal property that the person or a dependent of the person uses as a residence.” Note: Statute text shows the $125,000 base; $182,625 is the 2025-04-01 inflation-adjusted amount per exemptions_proposed.yaml (adjustment table not read). Medical-debt judgments: lien attaches but enforcement is delayed until sale (2329.66(A)(1)(a)).
- **Homestead declaration required.** Note: No declaration requirement appears in 2329.66(A)(1).
- **HOA superpriority.** Text: “is effective on the date that a certificate of lien ... is filed for record in the office of the recorder” Note: Planned communities (ch. 5312) not read.
- **Mechanic's lien: suit deadline.** Text: “continue in force for six years after an affidavit is filed in the office of the county recorder”
- **Foreclosure surplus.** Text: “shall deliver any balance remaining after satisfying the writ of execution, with interest and costs, to the clerk of the court that issued the writ of execution not later than forty-five days after confirmation of the sale” Note: Claim deadline and claimant order in (A)(1)-(2) not read (H.B. 315, 135th GA).
- **Tax-sale surplus.** Text: “upon demand by such owner, within three years from the date of receipt, shall pay such excess to the owner. If the owner does not demand payment of the excess within three years, then the excess shall be forfeited” **Sources disagree:** Forfeiture after 3 years and direct land-bank transfers are being challenged under Tyler v. Hennepin County (2023) (Cuyahoga class action reported 2025); H.B. 86 (136th GA) proposed 2 years, status not found.
- **Judgment assignment.** Note: No Ohio statute on recording an assignment of judgment was found in this pass.

## Louisiana (LA)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [La. Civ. Code art. 3300](https://legis.la.gov/Legis/Law.aspx?d=110350) | high | |
| How the lien is created | Judicial mortgage: judgment filed with the parish recorder of mortgages | [La. Civ. Code art. 3300](https://legis.la.gov/Legis/Law.aspx?d=110350) | high | |
| Lien duration (years) | 10 (from date of the judgment) | [La. Civ. Code art. 3359](https://legis.la.gov/Legis/Law.aspx?d=110407) | high | |
| Judgment enforceable (years) | 10 (from signing (or finality if appealed)) | [La. Civ. Code art. 3501](https://www.legis.la.gov/legis/Law.aspx?d=110527) | high | |
| Renewal / revival | Judgment: revive before it prescribes (C.C.P. art. 2031), as often as wanted, each revival 10 more years. Judicial mortgage: record a notice of reinscription before it lapses (+10 years from recording); both are needed | [La. Civ. Code arts. 3501, 3364; La. C.C.P. art. 2031](https://legis.la.gov/Legis/Law.aspx?d=110413) | high | |
| Renewal keeps priority | yes | [La. Civ. Code arts. 3364, 3365](https://legis.la.gov/Legis/Law.aspx?d=110414) | high | |
| Dormancy | **unknown** | — | low | |
| Post-judgment interest basis | Judicial interest rate set yearly by the Commissioner of Financial Institutions | La. R.S. 13:4202 | medium | |
| Pause: bankruptcy | **unknown** | — | low | |
| Pause: appeal / supersedeas | Prescription of the judgment runs from finality when appealed | [La. Civ. Code art. 3501](https://www.legis.la.gov/legis/Law.aspx?d=110527) | high | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Recordation of a mortgage lapses 10 years after the instrument date; if any described obligation matures 9+ years after the date, 6 years after the latest maturity; reinscription before lapse adds 10 years | [La. Civ. Code arts. 3357, 3358, 3364](https://legis.la.gov/Legis/Law.aspx?d=110406) | high | |
| Tenancy by the entirety exists | no | — | medium | |
| TBE: creditor of one spouse | not applicable | — | medium | |
| Community property state | yes | La. Civ. Code art. 2334 ff. (not read) | medium | |
| Homestead exemption | 35000 | La. R.S. 20:1 | medium | |
| Homestead declaration required | no | La. R.S. 20:1 | low | |
| HOA superpriority | **unknown** | — | low | |
| Mechanic's lien: suit deadline | **unknown** | La. R.S. 9:4823 | low | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | Excess held 1 year from the notice for persons with an interest; notice within 30 days of sale; claim by affidavit; unclaimed excess reverts to the political subdivision | [La. R.S. 47:2211 (Acts 2024 No. 774 and 2025 No. 411, eff. 2026-01-01)](https://legis.la.gov/Legis/Law.aspx?d=631587) | high | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “A judicial mortgage is created by filing a judgment with the recorder of mortgages.”
- **How the lien is created.** Text: “A judicial mortgage is created by filing a judgment with the recorder of mortgages.”
- **Lien duration (years).** Text: “The effect of recordation of a judgment creating a judicial mortgage ceases ten years after the date of the judgment.”
- **Judgment enforceable (years).** Text: “A money judgment rendered by a trial court of this state is prescribed by the lapse of ten years from its signing if no appeal has been taken, or, if an appeal has been taken, it is prescribed by the lapse of ten years from the time the judgment becomes final.”
- **Renewal / revival.** Text: “A notice of reinscription that is recorded before the effect of recordation ceases continues that effect for ten years from the date the notice is recorded.” Note: C.C.P. art. 2031 text not read. 2014 revision comments (Act 281) say timely reinscription and timely revival are both needed (secondary).
- **Renewal keeps priority.** Text: “A notice of reinscription that is recorded after the effect of recordation of the instrument sought to be reinscribed has ceased, again produces the effects of recordation, but only from the time that the notice of reinscription is recorded.” Note: True only for reinscription before lapse (art. 3364 'continues that effect'); late reinscription ranks from its own recording (art. 3365).
- **Dormancy.** Note: Louisiana uses prescription (art. 3501), not dormancy.
- **Post-judgment interest basis.** Note: From sol_proposed.yaml; statute text not read in this pass.
- **Pause: bankruptcy.** Note: Not found; see federal.bankruptcy_stay_extension.
- **Pause: appeal / supersedeas.** Text: “if an appeal has been taken, it is prescribed by the lapse of ten years from the time the judgment becomes final” Note: The judicial mortgage period (art. 3359) still runs from the judgment date.
- **Pause: debtor absence.** Note: Not researched.
- **Pause or effect: death.** Note: Not researched.
- **Old mortgages (expiry of record).** Text: “if any part of the described obligation matures nine years or more after the date of the instrument, the effect of recordation ceases six years after the latest maturity date described in the instrument”
- **Tenancy by the entirety exists.** Note: Civil-law state with no tenancy by the entirety (exemptions_proposed.yaml: None).
- **TBE: creditor of one spouse.** Note: No TBE.
- **Community property state.** Note: Louisiana is a community property state (general knowledge).
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml; statute not re-read.
- **Homestead declaration required.** Note: From exemptions_proposed.yaml (marked unverified).
- **HOA superpriority.** Note: Condominium privilege (R.S. 9:1123.115) not read.
- **Mechanic's lien: suit deadline.** Note: Private Works Act: privilege lapses if suit and notice of lis pendens are not filed within 1 year after the statement of claim (general knowledge, text not read).
- **Foreclosure surplus.** Note: Sheriff's sale proceeds distribution (C.C.P. art. 2373) not read.
- **Tax-sale surplus.** Text: “shall be held by the political subdivision for the benefit of persons holding an interest in the property for a period of one year from the date that notice is sent” Note: The 2024-25 acts replaced the tax-sale system from 2026-01-01; transition rules for older sales not read.
- **Judgment assignment.** Note: Not researched (assignment of rights, La. Civ. Code art. 2642 ff.).

## New York (NY)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | D | [N.Y. CPLR 5203(a)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5203) | high | |
| How the lien is created | Docketing of the judgment with the county clerk where the land lies (lower-court judgments by transcript, CPLR 5018, not read) | [N.Y. CPLR 5203(a)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5203) | high | |
| Lien duration (years) | 10 (from filing of the judgment-roll) | [N.Y. CPLR 5203(a)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5203) | high | |
| Judgment enforceable (years) | 20 (from when the creditor was first entitled to enforce) | [N.Y. CPLR 211(b)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_211) | high | |
| Renewal / revival | Action for a renewal judgment, which may be started in the year before 10 years from first docketing; the renewal judgment's lien starts when the original's 10 years end | [N.Y. CPLR 5014](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5014) | high | |
| Renewal keeps priority | **unknown** | [N.Y. CPLR 5014](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5014) | medium | |
| Dormancy | **unknown** | — | medium | |
| Post-judgment interest basis | 9% a year; 2% for consumer-debt judgments against natural persons entered on or after the 2021 amendment's effective date | [N.Y. CPLR 5004(a)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5004) | high | |
| Pause: bankruptcy | On motion, the court may extend the lien beyond 10 years for the time the creditor was stayed from enforcing, or to finish an execution sale begun before the 10 years ran | [N.Y. CPLR 5203(b)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5203) | high | |
| Pause: appeal / supersedeas | Same motion as above covers any stay of enforcement (including an appeal stay) | [N.Y. CPLR 5203(b)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5203) | high | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | A judgment entered after the debtor's death is not a lien under 5203(a) | [N.Y. CPLR 5203(a)(4)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5203) | high | |
| Old mortgages (expiry of record) | No automatic expiry of record; once the foreclosure limitations period has run, an owner may sue to cancel and discharge the mortgage of record | [N.Y. RPAPL 1501(4); CPLR 213(4) (6 years, not read)](https://newyork.public.law/laws/n.y._real_property_actions_and_proceedings_law_section_1501) | high | |
| Tenancy by the entirety exists | yes | EPTL 6-2.2 (not read) | medium | |
| TBE: creditor of one spouse | Partial: the debtor spouse's interest can be sold, subject to the other spouse's survivorship; no partition | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | $204,825 (10 NYC-area counties), lower tiers elsewhere; CPI-adjusted | [N.Y. CPLR 5206(a)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5206) | medium | |
| Homestead declaration required | no | [N.Y. CPLR 5206(a)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5206) | medium | |
| HOA superpriority | No: condominium common-charge lien is prior to all liens except taxes, first mortgages of record and certain public-agency mortgages | [N.Y. Real Prop. Law 339-z](https://newyork.public.law/laws/n.y._real_property_law_section_339-z) | high | |
| Mechanic's lien: suit deadline | 1 year after filing the notice of lien, unless foreclosure action and lis pendens are filed or an extension is filed (no extension for single-family dwellings) | [N.Y. Lien Law 17](https://newyork.public.law/laws/n.y._lien_law_section_17) | high | |
| Foreclosure surplus | **unknown** | N.Y. RPAPL 1361 (not read) | low | |
| Tax-sale surplus | Anyone with an interest just before the foreclosure judgment may claim; proceeding stays open at least 3 years after confirmation of the sale; unclaimed surplus is deemed abandoned and paid to the tax district | [N.Y. RPTL 1197(1), (4)-(5)](https://newyork.public.law/laws/n.y._real_property_tax_law_section_1197) | high | |
| Judgment assignment | Assignee must file a copy of the assignment instrument with the clerk of the court that entered the judgment (or the county clerk for docketed lower-court judgments) | [N.Y. CPLR 5019(c)](https://newyork.public.law/laws/n.y._civil_practice_law_and_rules_section_5019) | high | |

- **Lien method (D/R/C/E/X).** Text: “from the time of the docketing of the judgment with the clerk of the county in which the property is located until ten years after filing of the judgment-roll” Note: Official text: https://www.nysenate.gov/legislation/laws/CVP/5203 (blocked to automated reads; mirror cites it).
- **How the lien is created.** Text: “No transfer of an interest of the judgment debtor in real property ... is effective against the judgment creditor either from the time of the docketing of the judgment with the clerk of the county in which the property is located”
- **Lien duration (years).** Text: “until ten years after filing of the judgment-roll”
- **Judgment enforceable (years).** Text: “A money judgment is presumed to be paid and satisfied after the expiration of twenty years from the time when the party recovering it was first entitled to enforce it.” Note: Conclusive presumption except against a debtor who acknowledged or paid within the 20 years.
- **Renewal / revival.** Text: “An action may be commenced under subdivision one of this section during the year prior to the expiration of ten years since the first docketing of the judgment. ... The lien of a renewal judgment shall take effect upon the expiration of ten years from the first docketing of the original judgment.” **Sources disagree:** 5014 says the action 'may only be maintained between the original parties' to the judgment; whether an assignee may bring it is not stated in the text. For the buyer.
- **Renewal keeps priority.** Text: “The lien of a renewal judgment shall take effect upon the expiration of ten years from the first docketing of the original judgment.” Note: The text makes the renewal lien continuous with the original; it does not state priority over liens docketed in between. For the buyer.
- **Dormancy.** Note: No dormancy concept; 10-year lien and 20-year presumption instead.
- **Post-judgment interest basis.** Text: “Interest shall be at the rate of nine per centum per annum, except where otherwise provided by statute; provided the annual rate of interest to be paid in an action arising out of a consumer debt where a natural person is a defendant shall be two per centum per annum”
- **Pause: bankruptcy.** Text: “the court may order that the lien of a money judgment upon real property be effective after the expiration of ten years from the filing of the judgment-roll, for a period no longer than the time during which the judgment creditor was stayed from enforcing the judgment” Note: Requires a motion and a court order filed with the county clerk; not automatic.
- **Pause: appeal / supersedeas.** Text: “for a period no longer than the time during which the judgment creditor was stayed from enforcing the judgment”
- **Pause: debtor absence.** Note: Not found for liens.
- **Pause or effect: death.** Text: “when the judgment was entered after the death of the judgment debtor” Note: Effect of death on an existing lien's period not researched.
- **Old mortgages (expiry of record).** Text: “Where the period allowed by the applicable statute of limitation for the commencement of an action to foreclose a mortgage ... has expired, any person having an estate or interest in the real property ... may maintain an action ... to secure the cancellation and discharge of record of such encumbrance” Note: Foreclosure Abuse Prevention Act (2022) changed acceleration and tolling rules (not read).
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: Partial.
- **TBE: creditor of one spouse.** Note: From exemptions_proposed.yaml (case law, not read here).
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Text: “not exceeding one hundred fifty thousand dollars for the counties of Kings, Queens, New York, Bronx, Richmond, Nassau, Suffolk, Rockland, Westchester and Putnam; one hundred twenty-five thousand dollars for the counties of Dutchess, Albany, Columbia, Orange, Saratoga and Ulster; and seventy-five thousand dollars for the remaining counties” Note: Statute text gives base tiers ($150k/$125k/$75k); the adjusted amounts ($204,825 top tier, 2024-04-01) come from exemptions_proposed.yaml.
- **Homestead declaration required.** Text: “owned and occupied as a principal residence” Note: Exemption turns on ownership and occupancy; no declaration in the text read.
- **HOA superpriority.** Text: “prior to all other liens except only (i) liens for taxes on the unit ... (ii) all sums unpaid on a first mortgage of record”
- **Mechanic's lien: suit deadline.** Text: “No lien specified in this article shall be a lien for a longer period than one year after the notice of lien has been filed, unless within that time an action is commenced to foreclose the lien”
- **Foreclosure surplus.** Note: Mortgage foreclosure surplus procedure not read; RPTL 1197 points to it for tax foreclosures.
- **Tax-sale surplus.** Text: “Any person who had any right, title, interest, claim, lien or equity of redemption in or upon a parcel immediately prior to the issuance of the judgment of foreclosure may file a claim with the court” Note: Title 6 (Distribution of Surplus) was added after Tyler v. Hennepin County (2023).
- **Judgment assignment.** Text: “A person other than the party recovering a judgment who becomes entitled to enforce it, shall file in the office of the clerk of the court in which the judgment was entered ... a copy of the instrument on which his authority is based, acknowledged in the form required to entitle a deed to be recorded”

## New Jersey (NJ)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | D | [N.J.S.A. 2A:16-1; R. 4:101](https://www.stewart.com/content/dam/stewart/Microsites/new-jersey/pdfs/n2k-judgment-may-9-2023.pdf) | medium | |
| How the lien is created | Entry on the Superior Court Civil Judgment and Order Docket (statewide) | [N.J.S.A. 2A:16-1, 2A:16-11; R. 4:101](https://www.stewart.com/content/dam/stewart/Microsites/new-jersey/pdfs/n2k-judgment-may-9-2023.pdf) | medium | |
| Lien duration (years) | 20 (from entry) | [N.J.S.A. 2A:14-5; 2A:17-3](https://www.stewart.com/content/dam/stewart/Microsites/new-jersey/pdfs/n2k-judgment-may-9-2023.pdf) | medium | |
| Judgment enforceable (years) | 20 (from entry) | [N.J.S.A. 2A:17-3; 2A:14-5](https://law.justia.com/cases/new-jersey/appellate-division-published/2008/a2021-06-opn.html) | medium | |
| Renewal / revival | Revival by action within 20 years, extending 20 years | [N.J.S.A. 2A:14-5](https://law.justia.com/cases/new-jersey/appellate-division-published/2008/a2021-06-opn.html) | medium | |
| Renewal keeps priority | **unknown** | — | low | |
| Dormancy | **unknown** | — | low | |
| Post-judgment interest basis | Court-rule rate tied to the State Cash Management Fund | N.J. Ct. R. 4:42-11 | medium | |
| Pause: bankruptcy | A debtor may apply, one year or more after discharge, to cancel a docketed judgment | N.J.S.A. 2A:16-49.1 | low | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Residential foreclosure barred after the earliest of: 6 years after maturity; 36 years after recording; 20 years after uncured default (6 years for mortgages executed on or after 2019-04-29) | [N.J.S.A. 2A:50-56.1 (as amended by P.L.2019, c.67)](https://pub.njleg.gov/bills/2018/PL19/67_.HTM) | medium | |
| Tenancy by the entirety exists | yes | N.J.S.A. 46:3-17.2 to 17.4 (not read) | medium | |
| TBE: creditor of one spouse | Partial: creditor of one spouse can levy on and sell that spouse's survivorship right; no forced partition for TBE created after 1988 | N.J.S.A. 46:3-17.4; case law | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | none | — | medium | |
| Homestead declaration required | not applicable | — | medium | |
| HOA superpriority | Limited: up to 6 months of customary assessments unpaid before the lien is recorded rank ahead of the first mortgage; the priority expires 60 months after recording | [N.J.S.A. 46:8B-21(b)](https://law.justia.com/codes/new-jersey/title-46/section-46-8b-21/) | medium | |
| Mechanic's lien: suit deadline | **unknown** | N.J.S.A. 2A:44A-14 (not read) | low | |
| Foreclosure surplus | Surplus deposited with the Superior Court clerk; applications under N.J.S.2A:50-37 and the Rules of Court | [P.L.2024, c.39; N.J.S.A. 2A:50-37](https://pub.njleg.gov/bills/2024/PL24/39_.HTM) | medium | |
| Tax-sale surplus | Tax-certificate holder may not keep surplus equity; sheriff deposits surplus with the Superior Court clerk; owner or heirs claim by motion | [P.L.2024, c.39 (A3772, signed 2024-07-10), amending ch. 54:5](https://pub.njleg.gov/bills/2024/PL24/39_.HTM) | high | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Note: Statute text not reachable (official and mirror hosts blocked); title-insurer summary and Appellate Division opinions describe a docketed Superior Court judgment as a statewide lien.
- **Lien duration (years).** **Sources disagree:** Sources agree on 20 years for execution (2A:17-3) and action (2A:14-5) but do not squarely say whether the lien itself continues after a revival; flagged by the search summaries.
- **Judgment enforceable (years).** Note: Appellate Division (Adamar v. Mason, 2008): revivable within the first 20 years for another 20 (as summarized; opinion not read in full).
- **Renewal keeps priority.** Note: Not found.
- **Dormancy.** Note: No dormancy rule found.
- **Post-judgment interest basis.** Note: From sol_proposed.yaml; rule text not read.
- **Pause: bankruptcy.** Note: Cancellation after discharge, not tolling; tolling during the stay not found. Search summary only.
- **Pause: appeal / supersedeas.** Note: Not researched.
- **Pause: debtor absence.** Note: Not researched.
- **Pause or effect: death.** Note: Not researched.
- **Old mortgages (expiry of record).** Note: From Appellate Division opinions and a law-journal summary; the enacted chapter law (URL) was found but not read.
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: Partial.
- **TBE: creditor of one spouse.** Note: From exemptions_proposed.yaml; statute and cases not read here.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: No homestead exemption against judgment creditors (exemptions_proposed.yaml kind none).
- **Homestead declaration required.** Note: No homestead.
- **HOA superpriority.** Note: From court opinions quoting the statute (search summaries); statute page blocked.
- **Mechanic's lien: suit deadline.** Note: Construction Lien Law enforcement deadline not verified.
- **Foreclosure surplus.** Text: “Application for, and distribution of, surplus moneys held by the clerk of the court shall be made in accordance with N.J.S.2A:50-37 and the applicable Rules of Court.” Note: No claim deadline found.
- **Tax-sale surplus.** Text: “the sheriff of the county shall deposit with the clerk of the Superior Court any surplus funds derived from the judicial sale or the Internet auction” Note: Chapter law text read; no claim deadline found in it. Abandoned-property exception exists (not tabulated).
- **Judgment assignment.** Note: Not researched.

## Indiana (IN)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | D | [Ind. Code 34-55-9-2](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_34-55-9-2) | medium | |
| How the lien is created | Entry and indexing in the judgment docket of the county (circuit and courts of record, state or federal) | [Ind. Code 34-55-9-2(1)](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_34-55-9-2) | medium | |
| Lien duration (years) | 10 (from rendition) | [Ind. Code 34-55-9-2(2)](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_34-55-9-2) | medium | |
| Judgment enforceable (years) | 20 (from judgment) | [Ind. Code 34-11-2-12](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_34-11-2-12) | medium | |
| Renewal / revival | **unknown** | — | low | |
| Renewal keeps priority | **unknown** | — | low | |
| Dormancy | **unknown** | — | low | |
| Post-judgment interest basis | Up to 8% or the contract rate | Ind. Code 24-4.6-1-101 | low | |
| Pause: bankruptcy | **unknown** | [Ind. Code 34-55-9-2](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_34-55-9-2) | low | |
| Pause: appeal / supersedeas | Time restrained by an appeal is excluded from the 10-year lien period | [Ind. Code 34-55-9-2](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_34-55-9-2) | medium | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | Time restrained by the defendant's death is excluded from the 10-year lien period | [Ind. Code 34-55-9-2](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_34-55-9-2) | medium | |
| Old mortgages (expiry of record) | Mortgage expires 10 years after the last installment falls due, as shown by the record, unless foreclosure is brought within that time | [Ind. Code 32-28-4-1(a)-(b)](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_32-28-4-1) | medium | |
| Tenancy by the entirety exists | yes | Ind. Code 32-17-3-1 (not read) | medium | |
| TBE: creditor of one spouse | Shield: not reachable for one spouse's sole debt (not for joint debts) | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | 22750 | Ind. Code 34-55-10-2(c)(1); 750 IAC 1-1-1 | medium | |
| Homestead declaration required | no | — | low | |
| HOA superpriority | **unknown** | — | low | |
| Mechanic's lien: suit deadline | Complaint within 1 year after the notice of intention to hold a lien was recorded (or after a shorter owner-demand period, not read) | [Ind. Code 32-28-3-6(a)](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_32-28-3-6) | medium | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | Surplus goes to the tax sale surplus fund; claim by petition within 3 years after the tax sale, then transferred to the county general fund | [Ind. Code 6-1.1-24-7(e)-(f)](https://www.lawserver.com/law/state/indiana/in-code/indiana_code_6-1.1-24-7) | medium | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “constitute a lien upon real estate and chattels real liable to execution in the county where the judgment has been duly entered and indexed in the judgment docket” Note: Statute text read on a mirror current as of 2024 (iga.in.gov needs JavaScript).
- **How the lien is created.** Text: “after the time the judgment was entered and indexed”
- **Lien duration (years).** Text: “until the expiration of ten (10) years after the rendition of the judgment”
- **Judgment enforceable (years).** Text: “Every judgment and decree of any court of record of the United States, of Indiana, or of any other state shall be considered satisfied after the expiration of twenty (20) years.”
- **Renewal / revival.** Note: No statute extending the 10-year lien was found; renewal by action on the judgment is case law (not read).
- **Renewal keeps priority.** Note: Not found.
- **Dormancy.** Note: No dormancy rule found.
- **Post-judgment interest basis.** Note: From sol_proposed.yaml; text not read.
- **Pause: bankruptcy.** Note: Bankruptcy is not among the listed exclusions (appeal, injunction, death, agreement); whether a bankruptcy stay counts as an 'injunction' is for the buyer.
- **Pause: appeal / supersedeas.** Text: “exclusive of any time during which the party was restrained from proceeding on the lien by an appeal, an injunction, the death of the defendant, or the agreement of the parties entered of record”
- **Pause: debtor absence.** Note: Not listed in 34-55-9-2.
- **Pause or effect: death.** Text: “the death of the defendant”
- **Old mortgages (expiry of record).** Text: “A mortgage or vendor's lien upon real estate expires ten (10) years after the last installment of the debt secured by the mortgage or vendor's lien becomes due, as shown by the record” Note: Rule for mortgages with no maturity shown on the record (later subsections) not read; text from a 2024 mirror.
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: Shield.
- **TBE: creditor of one spouse.** Note: From exemptions_proposed.yaml.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml; not re-read.
- **Homestead declaration required.** Note: From exemptions_proposed.yaml (unverified).
- **HOA superpriority.** Note: Not researched.
- **Mechanic's lien: suit deadline.** Text: “The complaint must be filed not later than one (1) year after: (1) the date the statement and notice of intention to hold a lien was recorded”
- **Foreclosure surplus.** Note: Not researched.
- **Tax-sale surplus.** Text: “(2) within three (3) years after the date of sale of the parcel in the tax sale” Note: Text from a 2024 mirror; 2025-26 amendments after Tyler v. Hennepin County not checked.
- **Judgment assignment.** Note: Not researched.

## Michigan (MI)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [MCL 600.2803](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2803) | high | |
| How the lien is created | Notice of judgment lien recorded with the county register of deeds; attaches at recording (or when after-acquired property is acquired) | [MCL 600.2803](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2803) | high | |
| Lien duration (years) | 5 (from recording) | [MCL 600.2809(1), (3)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2809) | high | |
| Judgment enforceable (years) | 10 (from rendition) | [MCL 600.5809(3)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-5809) | high | |
| Renewal / revival | Lien: re-record once, with a second certified notice, recorded not less than 120 days before the initial 5-year expiry (lasts 5 years from re-recording). Judgment: renewed by an action on the judgment within 10 years | [MCL 600.2809(2), (4); 600.5809(3)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2809) | high | |
| Renewal keeps priority | **unknown** | [MCL 600.2807(2), 600.2809](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2807) | low | |
| Dormancy | **unknown** | — | medium | |
| Post-judgment interest basis | Complaints on or after 2002-07-01: written-instrument rate (max 13%) if the judgment is on such an instrument; otherwise the 600.6013(8) rate (1% plus 5-year Treasury note average, set twice yearly) | [MCL 600.6013(7)-(8)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-6013) | medium | |
| Pause: bankruptcy | No: a bankruptcy or insolvency filing does not toll or suspend the lien period | [MCL 600.2809(5)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2809) | high | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | No expiry-of-record statute found; foreclosure (judicial or by advertisement) must start within 15 years after the mortgage becomes due or the last payment | [MCL 600.5803](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-5803) | high | |
| Tenancy by the entirety exists | yes | [MCL 557.71](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-557-71) | high | |
| TBE: creditor of one spouse | Shield: a judgment lien does not attach to entireties property unless the judgment is against both spouses | [MCL 600.2807(1)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-2807) | high | |
| Community property state | no | — | medium | |
| Homestead exemption | 3500 | MCL 600.6023(1)(g) | medium | |
| Homestead declaration required | no | — | low | |
| HOA superpriority | No, with one exception: a condominium assessment lien ranks after taxes and a first mortgage of record, but past-due assessments in a recorded notice of lien rank ahead of a first mortgage recorded later | [MCL 559.208(1)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-559-208) | high | |
| Mechanic's lien: suit deadline | 1 year after the claim of lien was recorded | [MCL 570.1117(1)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-570-1117) | high | |
| Foreclosure surplus | Surplus after a foreclosure by advertisement is paid on demand to the mortgagor, legal representatives or assigns, unless claims are filed (junior lienholders, 600.3252 remainder) | [MCL 600.3252](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-600-3252) | medium | |
| Tax-sale surplus | Claimant (legal interest before foreclosure) must submit the Treasury notice of intention by the July 1 after the foreclosure takes effect, then move in circuit court | [MCL 211.78t(1)-(2)](https://www.legislature.mi.gov/Laws/MCL?objectName=mcl-211-78t) | high | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “A judgment lien attaches to a judgment debtor's interest in real property if a notice of judgment lien is recorded in accordance with this chapter in the land title records of the register of deeds for the county where the property is located.”
- **How the lien is created.** Text: “The judgment lien attaches at the time the notice of judgment lien is recorded or, for after acquired property, at the time the judgment debtor acquires the interest in the property.”
- **Lien duration (years).** Text: “Unless subsection (2) or (3) applies, a judgment lien expires 5 years after the date it is recorded.” Note: Ends earlier if the judgment expires first (2809(3)).
- **Judgment enforceable (years).** Text: “the period of limitations is 10 years for an action founded upon a judgment or decree rendered in a court of record of this state ... from the time of the rendition of the judgment or decree”
- **Renewal / revival.** Text: “A judgment lien may be rerecorded only once. A judgment lien is rerecorded by recording with the register of deeds, not less than 120 days before the initial expiration date under subsection (1), a second notice of judgment lien that has been certified by the clerk of the court that entered the judgment.”
- **Renewal keeps priority.** Note: Priority runs from recording (2807(2)); whether a re-recorded lien keeps the first date is not stated.
- **Dormancy.** Note: No dormancy rule; 10-year limitation instead.
- **Post-judgment interest basis.** Text: “The rate under this subsection shall not exceed 13% per year compounded annually.” Note: Subsection (8) formula from sol_proposed.yaml; only (7) was read.
- **Pause: bankruptcy.** Text: “The filing of a state or federal insolvency proceeding by the judgment debtor does not toll or suspend the time period in which a judgment lien is effective.”
- **Pause: appeal / supersedeas.** Note: Not found in 600.2801-.2819.
- **Pause: debtor absence.** Note: Not researched.
- **Pause or effect: death.** Note: Not researched.
- **Old mortgages (expiry of record).** Text: “unless he commences the action or proceeding within 15 years after the mortgage becomes due or within 15 years after the last payment was made on the mortgage” Note: Marketable Record Title Act (MCL 565.101 ff.) not read.
- **Tenancy by the entirety exists.** Text: “A husband and wife shall be equally entitled to the rents, products, income, or profits, and to the control and management of real or personal property held by them as tenants by the entirety.”
- **TBE: creditor of one spouse.** Text: “A judgment lien does not attach to an interest in real property owned as tenants by the entirety unless the underlying judgment is entered against both the husband and wife.”
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml (non-bankruptcy); not re-read.
- **Homestead declaration required.** Note: From exemptions_proposed.yaml (unverified).
- **HOA superpriority.** Text: “before other liens except tax liens on the condominium unit in favor of any state or federal taxing authority and sums unpaid on a first mortgage of record, except that past due assessments that are evidenced by a notice of lien recorded as set forth in subsection (3) have priority over a first mortgage recorded subsequent to the recording of the notice of lien”
- **Mechanic's lien: suit deadline.** Text: “Proceedings for the enforcement of a construction lien and the foreclosure of any interests subject to the construction lien shall not be brought later than 1 year after the date the claim of lien was recorded.”
- **Foreclosure surplus.** Text: “the surplus shall be paid over by the officer or other person on demand, to the mortgagor, his legal representatives or assigns, unless at the time of the sale, or before the surplus shall be so paid over” Note: Deadline not stated in the text read.
- **Tax-sale surplus.** Text: “by the July 1 immediately following the effective date of the foreclosure of the property, a claimant seeking remaining proceeds for the property must notify the foreclosing governmental unit using a form prescribed by the department of treasury” Note: Sales before 2020-07-18 depend on Rafaeli retroactivity (211.78t(1)(b)); the Michigan Supreme Court's later retroactivity ruling (Schafer v. Kent County, 2024) is from general knowledge, not read.
- **Judgment assignment.** Note: Not researched.

## Georgia (GA)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [O.C.G.A. 9-12-86(b)](https://law.onecle.com/georgia/title-9/9-12-86.html) | medium | |
| How the lien is created | Judgment or writ of fieri facias recorded with the clerk of superior court of the county where the land is and indexed (general execution docket); as to good-faith buyers the lien dates from GED entry | [O.C.G.A. 9-12-81, 9-12-86](https://law.onecle.com/georgia/title-9/9-12-86.html) | medium | |
| Lien duration (years) | **unknown** | [O.C.G.A. 9-12-60](https://law.onecle.com/georgia/title-9/9-12-60.html) | medium | |
| Judgment enforceable (years) | 7 (from rendition, then each qualifying docket entry) | [O.C.G.A. 9-12-60(a)-(b)](https://law.onecle.com/georgia/title-9/9-12-60.html) | medium | |
| Renewal / revival | Keep alive by entries on the general execution docket at least every 7 years (levy entries or notices of public enforcement efforts); once dormant, revive by action or scire facias within 3 years | [O.C.G.A. 9-12-60(a)(2)-(3), (b); 9-12-61](https://law.onecle.com/georgia/title-9/9-12-61.html) | medium | |
| Renewal keeps priority | **unknown** | — | low | |
| Dormancy | Dormant and unenforceable after 7 years without execution entered on the GED or a qualifying entry; child and spousal support excepted | [O.C.G.A. 9-12-60(a), (d)](https://law.onecle.com/georgia/title-9/9-12-60.html) | medium | |
| Post-judgment interest basis | Prime rate + 3% | O.C.G.A. 7-4-12 | medium | |
| Pause: bankruptcy | **unknown** | — | low | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Title under a security deed reverts to the grantor 7 years after the stated maturity of the debt (or last installment); if the deed states a perpetual or indefinite security interest, the later of 7 years after maturity or 20 years after the deed date | [O.C.G.A. 44-14-80(a)(1)](https://law.onecle.com/georgia/title-44/44-14-80.html) | medium | |
| Tenancy by the entirety exists | no | — | medium | |
| TBE: creditor of one spouse | not applicable | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | 21500 | O.C.G.A. 44-13-1 | medium | |
| Homestead declaration required | no | — | low | |
| HOA superpriority | No: condominium assessment lien ranks after ad valorem taxes, any first priority mortgage, mortgages recorded before the declaration, and certain secondary purchase-money mortgages | [O.C.G.A. 44-3-109(a)](https://law.onecle.com/georgia/title-44/44-3-109.html) | medium | |
| Mechanic's lien: suit deadline | **unknown** | O.C.G.A. 44-14-361.1 (not read) | low | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | Excess paid to owners as their interests appear in order of priority; a bare judgment lien has been held not enough (Denhardt); unclaimed funds go to the state after 5 years | [O.C.G.A. 48-4-5](https://law.justia.com/codes/georgia/2020/title-48/chapter-4/article-1/section-48-4-5) | medium | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “shall in any way affect or become a lien upon the title to real property until the judgment, decree, order, or writ of fieri facias is recorded in the office of the clerk of the superior court of the county in which the real property is located and is entered in the indexes to the applicable records” Note: Text from a mirror last modified 2016 (official Georgia code needs JavaScript; Justia blocked). The superior court clerk keeps GA land records and the general execution docket. **Sources disagree:** sol_proposed.yaml codes GA as D/R; 9-12-86(b) requires recording in the county where the land lies before any lien on real property.
- **How the lien is created.** Text: “Such entries and recordings must be requested and paid for by the plaintiff or the defendant, or his attorney at law.”
- **Lien duration (years).** Note: No separate lien term found; the lien lasts while the judgment is not dormant (7-year cycles, see judgment_dormancy).
- **Judgment enforceable (years).** Text: “When seven years shall elapse after the rendition of the judgment before execution is issued thereon and is entered on the general execution docket” Note: Courts read 9-12-60 and -61 together as a 10-year outer limit when nothing is done (7 + 3 revival).
- **Renewal / revival.** Text: “When any judgment obtained in any court becomes dormant, the same may be renewed or revived by an action or by scire facias, at the option of the holder of the judgment, within three years from the time it becomes dormant.”
- **Renewal keeps priority.** Note: Not found.
- **Dormancy.** Text: “A judgment shall become dormant and shall not be enforced”
- **Post-judgment interest basis.** Note: From sol_proposed.yaml; not read.
- **Pause: bankruptcy.** Note: Not found.
- **Pause: appeal / supersedeas.** Note: Not found.
- **Pause: debtor absence.** Note: Not found.
- **Pause or effect: death.** Note: Not found.
- **Old mortgages (expiry of record).** Text: “shall revert to the grantor ... at the expiration of seven years from the maturity of the debt or debts or the maturity of the last installment thereof as stated or fixed in the record of the conveyance” Note: Mirror last modified 2016; rule when no maturity is stated (a)(2) not read.
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: None.
- **TBE: creditor of one spouse.** Note: No TBE.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml (non-bankruptcy); bankruptcy $50,000/$100,000 from 2026-07-01 (44-13-100).
- **Homestead declaration required.** Note: From exemptions_proposed.yaml (unverified).
- **HOA superpriority.** Text: “(2) The lien of any first priority mortgage covering the unit and the lien of any mortgage recorded prior to the recording of the declaration” Note: Mirror last modified 2016; property owners' associations (44-3-232) not read.
- **Mechanic's lien: suit deadline.** Note: Recent amendments reportedly set 365 days after filing the claim of lien; not verified.
- **Foreclosure surplus.** Note: Not researched.
- **Tax-sale surplus.** Text: “to the owner or owners as their interests appear in the order of priority” Note: From research_notes/Judgment equity data and tasks/exemptions_imminent_sales.md (2020 Justia text); not re-read.
- **Judgment assignment.** Note: Transfer of fi. fa. entry rule not found in this pass.

## Alabama (AL)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [Ala. Code 6-9-210, 6-9-211](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_6-9-211) | medium | |
| How the lien is created | Certificate of judgment filed and registered with the judge of probate of the county | [Ala. Code 6-9-210, 6-9-211](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_6-9-211) | medium | |
| Lien duration (years) | 10 (from date of the judgment) | [Ala. Code 6-9-211](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_6-9-211) | medium | |
| Judgment enforceable (years) | 20 (from entry) | [Ala. Code 6-9-190](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_6-9-190) | medium | |
| Renewal / revival | Revival of the judgment (not after 20 years from entry); no statute extending the 10-year lien was found | [Ala. Code 6-9-190](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_6-9-190) | low | |
| Renewal keeps priority | **unknown** | — | low | |
| Dormancy | Presumed satisfied after 10 years from entry with no execution, or 10 years from the last execution (rebuttable) | [Ala. Code 6-9-191](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_6-9-191) | medium | |
| Post-judgment interest basis | 7.5% fixed | Ala. Code 8-8-10 | low | |
| Pause: bankruptcy | Insolvency proceedings do not impair the lien, except a bankruptcy filed within 4 months after the certificate was recorded | [Ala. Code 6-9-211](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_6-9-211) | medium | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | **unknown** | — | low | |
| Tenancy by the entirety exists | no | — | medium | |
| TBE: creditor of one spouse | not applicable | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | 18800 | Ala. Code 6-10-2 | medium | |
| Homestead declaration required | no | Ala. Code 6-10-20 | low | |
| HOA superpriority | **unknown** | — | low | |
| Mechanic's lien: suit deadline | 6 months after the whole debt matures | [Ala. Code 35-11-221](https://www.lawserver.com/law/state/alabama/al-code/alabama_code_35-11-221) | medium | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | Excess funds claim period shortened to 3 years after the tax sale (previously up to 10 years), then to the county | [Ala. Code 40-10-28 as amended by Act 2024 HB270](https://legiscan.com/AL/text/HB270/id/2987949/Alabama-2024-HB270-Enrolled.pdf) | medium | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “Every judgment, a certificate of which has been filed as provided in Section 6-9-210, shall be a lien in the county where filed on all property of the defendant which is subject to levy and sale under execution” Note: Text read on a mirror current as of 2024.
- **How the lien is created.** Text: “The filing of said certificate of judgment, as provided in Section 6-9-210, shall be notice to all persons of the existence of the lien thereby created.”
- **Lien duration (years).** Text: “such lien shall continue for 10 years after the date of such judgment” Note: Continues past 10 years against property named in an enforcement action begun within 10 years with a lis pendens filed in probate.
- **Judgment enforceable (years).** Text: “A judgment cannot be revived after the lapse of 20 years from its entry.”
- **Renewal / revival.** Note: Revival procedure and its effect on the lien not read.
- **Renewal keeps priority.** Note: Not found.
- **Dormancy.** Text: “If 10 years have elapsed from the entry of the judgment without issue of execution or if 10 years have elapsed since the date of the last execution issued, the judgment must be presumed satisfied”
- **Post-judgment interest basis.** Note: From sol_proposed.yaml; not read.
- **Pause: bankruptcy.** Text: “No insolvency proceedings or declaration of insolvency shall affect or impair such lien, except bankruptcy proceedings instituted within four months after the filing of the certificate of judgment for record” Note: Not a tolling rule; the 4-month window reflects the old Bankruptcy Act (now 90 days, 11 U.S.C. 547).
- **Pause: appeal / supersedeas.** Note: Not found.
- **Pause: debtor absence.** Note: Not found.
- **Pause or effect: death.** Note: Not found.
- **Old mortgages (expiry of record).** Note: No Alabama ancient-mortgage statute found in this pass.
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: None (tenancy in common).
- **TBE: creditor of one spouse.** Note: No TBE.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml; $20,475 from 2027-04-01 there.
- **Homestead declaration required.** Note: Declaration is optional per exemptions_proposed.yaml (unverified).
- **HOA superpriority.** Note: Condominium Act 35-8A-316 not read.
- **Mechanic's lien: suit deadline.** Text: “Any action for the enforcement of the lien declared in this division must be commenced within six months after the maturity of the entire indebtedness secured thereby”
- **Foreclosure surplus.** Note: Not researched.
- **Tax-sale surplus.** Text: “within three years after the tax sale has occurred” Note: From the enrolled bill as summarized in search results; enrolled text not read. A constitutional challenge is reported (outcome not found).
- **Judgment assignment.** Note: Not researched.

## Texas (TX)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [Tex. Prop. Code 52.001](https://texas.public.law/statutes/tex._prop._code_section_52.001) | high | |
| How the lien is created | Abstract of judgment recorded and indexed by the county clerk; no lien on exempt (homestead) property | [Tex. Prop. Code 52.001](https://texas.public.law/statutes/tex._prop._code_section_52.001) | high | |
| Lien duration (years) | 10 (from recording and indexing of the abstract) | [Tex. Prop. Code 52.006(a)](https://texas.public.law/statutes/tex._prop._code_section_52.006) | high | |
| Judgment enforceable (years) | 10 (from rendition, then each writ of execution) | [Tex. Civ. Prac. & Rem. Code 34.001](https://texas.public.law/statutes/tex._civ._practice_and_remedies_code_section_34.001) | high | |
| Renewal / revival | Issue a writ of execution within each 10-year period to prevent dormancy; a dormant judgment may be revived by scire facias or action of debt within 2 years of dormancy; a subsequent abstract creates a lien when recorded | [Tex. Civ. Prac. & Rem. Code 34.001(b), 31.006; Prop. Code 52.001](https://texas.public.law/statutes/tex._civ._practice_and_remedies_code_section_31.006) | high | |
| Renewal keeps priority | **unknown** | [Tex. Prop. Code 52.001](https://texas.public.law/statutes/tex._prop._code_section_52.001) | low | |
| Dormancy | Dormant if no writ issues within 10 years of rendition, or no second writ within 10 years of the first; child support excepted; lien ends on dormancy | [Tex. Civ. Prac. & Rem. Code 34.001; Prop. Code 52.006(a)](https://texas.public.law/statutes/tex._civ._practice_and_remedies_code_section_34.001) | high | |
| Post-judgment interest basis | Prime rate published by the Federal Reserve Board, floor 5%, cap 15%, set monthly by the consumer credit commissioner | [Tex. Fin. Code 304.003(c)](https://texas.public.law/statutes/tex._fin._code_section_304.003) | high | |
| Pause: bankruptcy | **unknown** | — | low | |
| Pause: appeal / supersedeas | A lien can be established pending appeal under a separate section (52.0011) | [Tex. Prop. Code 52.0011 (referenced in 52.001)](https://texas.public.law/statutes/tex._prop._code_section_52.001) | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Foreclosure must be brought within 4 years after the cause of action accrues (installment notes: from maturity of the last note or installment); on expiry the lien and power of sale become void | [Tex. Civ. Prac. & Rem. Code 16.035(a), (d), (e)](https://texas.public.law/statutes/tex._civ._practice_and_remedies_code_section_16.035) | high | |
| Tenancy by the entirety exists | no | — | medium | |
| TBE: creditor of one spouse | not applicable | — | medium | |
| Community property state | yes | Tex. Fam. Code 3.002 (not read) | medium | |
| Homestead exemption | unlimited (acreage only) | Tex. Const. art. XVI, ss. 50-51; Prop. Code 41.002 | medium | |
| Homestead declaration required | no | — | low | |
| HOA superpriority | **unknown** | — | low | |
| Mechanic's lien: suit deadline | Suit to foreclose by the first anniversary of the last day the claimant could file the lien affidavit | [Tex. Prop. Code 53.158(a)](https://texas.public.law/statutes/tex._prop._code_section_53.158) | high | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | Petition in the court that ordered the sale before the second anniversary of the sale | [Tex. Tax Code 34.04(a)](https://texas.public.law/statutes/tex._tax_code_section_34.04) | high | |
| Judgment assignment | A judgment may be sold if the transfer is in writing; an acknowledged or sworn transfer may be filed with the suit papers | [Tex. Prop. Code 12.014(a)-(b)](https://texas.public.law/statutes/tex._prop._code_section_12.014) | high | |

- **Lien method (D/R/C/E/X).** Text: “a first or subsequent abstract of judgment, when it is recorded and indexed in accordance with this chapter, if the judgment is not then dormant, constitutes a lien on and attaches to any real property of the defendant, other than real property exempt from seizure or forced sale”
- **How the lien is created.** Text: “other than real property exempt from seizure or forced sale under Chapter 41, the Texas Constitution, or any other law”
- **Lien duration (years).** Text: “a judgment lien continues for 10 years following the date of recording and indexing the abstract, except that if the judgment becomes dormant during that period the lien ceases to exist” Note: State and state-agency judgments: 20 years, renewable once for 20 (52.006(b)).
- **Judgment enforceable (years).** Text: “If a writ of execution is not issued within 10 years after the rendition of a judgment of a court of record or a justice court, the judgment is dormant”
- **Renewal / revival.** Text: “A dormant judgment may be revived by scire facias or by an action of debt brought not later than the second anniversary of the date that the judgment becomes dormant.”
- **Renewal keeps priority.** Text: “a first or subsequent abstract of judgment, when it is recorded and indexed” Note: A subsequent abstract is a new recording; whether it relates back is not stated. For the buyer.
- **Dormancy.** Text: “If a writ of execution is issued within 10 years after rendition of a judgment but a second writ is not issued within 10 years after issuance of the first writ, the judgment becomes dormant.”
- **Post-judgment interest basis.** Text: “the prime rate as published by the Board of Governors of the Federal Reserve System on the date of computation”
- **Pause: bankruptcy.** Note: Not found; see federal.bankruptcy_stay_extension.
- **Pause: appeal / supersedeas.** Text: “Except as provided by Section 52.0011 (Establishment of Lien Pending Appeal of Judgment)” Note: 52.0011 not read; no tolling rule found.
- **Pause: debtor absence.** Note: CPRC 16.063 (absence) not read; whether it reaches dormancy is unclear.
- **Pause or effect: death.** Note: Not researched.
- **Old mortgages (expiry of record).** Text: “On the expiration of the four-year limitations period, the real property lien and a power of sale to enforce the real property lien become void.” Note: Recorded extensions under 16.036 (not read) can extend.
- **Tenancy by the entirety exists.** Note: Community property state; exemptions_proposed.yaml: None.
- **TBE: creditor of one spouse.** Note: No TBE.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml (kind unlimited); judgment liens do not attach to homestead (52.001).
- **Homestead declaration required.** Note: From exemptions_proposed.yaml (unverified); a voluntary designation exists (Prop. Code 41.005, not read).
- **HOA superpriority.** Note: Prop. Code ch. 209 / 82.113 not read.
- **Mechanic's lien: suit deadline.** Text: “suit must be brought to foreclose the lien not later than the first anniversary of the last day a claimant may file the lien affidavit under Section 53.052” Note: Subsection (a-2) extension not read.
- **Foreclosure surplus.** Note: Nonjudicial sale excess proceeds rule not researched.
- **Tax-sale surplus.** Text: “The petition must be filed before the second anniversary of the date of the sale of the property.”
- **Judgment assignment.** Text: “A judgment or part of a judgment of a court of record ... may be sold, regardless of whether the judgment or cause of action is assignable in law or equity, if the transfer is in writing.” Note: Third-party debt collectors file a surety bond with the Secretary of State (Fin. Code 392.101, not read).

## California (CA)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [Cal. Code Civ. Proc. 697.310(a)](https://california.public.law/codes/code_of_civil_procedure_section_697.310) | high | |
| How the lien is created | Abstract of judgment recorded with the county recorder | [Cal. Code Civ. Proc. 697.310(a)](https://california.public.law/codes/code_of_civil_procedure_section_697.310) | high | |
| Lien duration (years) | 10 (from entry of the judgment) | [Cal. Code Civ. Proc. 697.310(b)](https://california.public.law/codes/code_of_civil_procedure_section_697.310) | high | |
| Judgment enforceable (years) | 10 (from entry) | [Cal. Code Civ. Proc. 683.020](https://california.public.law/codes/code_of_civil_procedure_section_683.020) | high | |
| Renewal / revival | Application for renewal filed before the 10 years expire; not within 5 years of a prior renewal; medical-debt judgments under $200,000 and personal-debt judgments under $50,000 may be renewed only once. Lien extended only if a certified copy of the application is recorded before the lien expires | [Cal. Code Civ. Proc. 683.110(b)-(c), 683.130(a), 683.180(a)](https://california.public.law/codes/code_of_civil_procedure_section_683.110) | high | |
| Renewal keeps priority | yes | [Cal. Code Civ. Proc. 683.180(a)-(b)](https://california.public.law/codes/code_of_civil_procedure_section_683.180) | medium | |
| Dormancy | **unknown** | — | medium | |
| Post-judgment interest basis | 10% a year; 5% for judgments entered (or renewed) on or after 2023-01-01 on medical-expense claims under $200,000 or personal-debt claims under $50,000 | [Cal. Code Civ. Proc. 685.010(a)](https://california.public.law/codes/code_of_civil_procedure_section_685.010) | high | |
| Pause: bankruptcy | **unknown** | — | low | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Lien expires the later of 10 years after final maturity shown in the recorded evidence of debt, or 60 years after recording if no maturity is ascertainable; a recorded notice of intent to preserve adds 10 years from its recording | [Cal. Civ. Code 882.020(a)](https://california.public.law/codes/civil_code_section_882.020) | high | |
| Tenancy by the entirety exists | no | — | medium | |
| TBE: creditor of one spouse | not applicable | — | medium | |
| Community property state | yes | Cal. Fam. Code 760 (not read) | medium | |
| Homestead exemption | greater of county median or a floor, with a cap (formula; sources disagree on 2026 amounts) | Cal. Code Civ. Proc. 704.730 | medium | |
| Homestead declaration required | no | Cal. Code Civ. Proc. 704.910 ff. | low | |
| HOA superpriority | **unknown** | — | low | |
| Mechanic's lien: suit deadline | 90 days after recording the claim of lien, unless credit is extended by recorded notice | [Cal. Civ. Code 8460(a)](https://california.public.law/codes/civil_code_section_8460) | high | |
| Foreclosure surplus | After a trustee's sale with surplus, the trustee notifies everyone with a recorded interest just before the sale within 30 days of the trustee's deed; claims then follow 2924j | [Cal. Civ. Code 2924j(a), 2924k](https://california.public.law/codes/civil_code_section_2924j) | high | |
| Tax-sale surplus | Any party of interest may claim excess proceeds within 1 year after the tax collector's deed is recorded (postmark rule) | [Cal. Rev. & Tax. Code 4675(a)](https://california.public.law/codes/revenue_and_taxation_code_section_4675) | high | |
| Judgment assignment | Assignee becomes assignee of record by filing an acknowledgment of assignment of judgment with the clerk of the court | [Cal. Code Civ. Proc. 673(a)](https://california.public.law/codes/code_of_civil_procedure_section_673) | high | |

- **Lien method (D/R/C/E/X).** Text: “a judgment lien on real property is created under this section by recording an abstract of a money judgment with the county recorder”
- **How the lien is created.** Text: “by recording an abstract of a money judgment with the county recorder”
- **Lien duration (years).** Text: “a judgment lien created under this section continues until 10 years from the date of entry of the judgment”
- **Judgment enforceable (years).** Text: “upon the expiration of 10 years after the date of entry of a money judgment ... (a) The judgment may not be enforced.”
- **Renewal / revival.** Text: “a judgment creditor may renew the period of enforceability of the following types of money judgments only once”
- **Renewal keeps priority.** Text: “the duration of the judgment lien is extended until 10 years from the date of the filing of the application for renewal if, before the expiration of the judgment lien, a certified copy of the application for renewal is recorded” Note: Text extends the same lien (so its date stands); not extended against property transferred subject to the lien before the renewal application (683.180(b)). 'Keeps priority' is an inference for the buyer.
- **Dormancy.** Note: No dormancy concept; 10-year enforceability with renewal.
- **Post-judgment interest basis.** Text: “interest accrues at the rate of 5 percent per annum on the principal amount of a money judgment remaining unsatisfied in the following cases”
- **Pause: bankruptcy.** Note: Not researched; see federal.bankruptcy_stay_extension.
- **Pause: appeal / supersedeas.** Note: Not researched.
- **Pause: debtor absence.** Note: Not researched.
- **Pause or effect: death.** Note: Not researched (CCP 686.010 ff. not read).
- **Old mortgages (expiry of record).** Text: “(1) If the final maturity date ... is ascertainable from the recorded evidence of indebtedness, 10 years after that date. (2) If the final maturity date ... is not ascertainable ... 60 years after the date the instrument that created the security interest was recorded.”
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: None.
- **TBE: creditor of one spouse.** Note: No TBE.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml (formula_or_conflict); amounts there.
- **Homestead declaration required.** Note: Automatic homestead; declared homestead optional (exemptions_proposed.yaml, unverified).
- **HOA superpriority.** Note: Davis-Stirling priority section (Civ. Code 5680 area) not read.
- **Mechanic's lien: suit deadline.** Text: “The claimant shall commence an action to enforce a lien within 90 days after recordation of the claim of lien.”
- **Foreclosure surplus.** Text: “within 30 days of the execution of the trustee's deed resulting from a sale in which there are proceeds remaining ... the trustee shall send written notice to all persons with recorded interests in the real property as of the date immediately prior to the trustee's sale” Note: Claim deadline in 2924j(b) not read.
- **Tax-sale surplus.** Text: “at any time prior to the expiration of one year following the recordation of the tax collector's deed to the purchaser”
- **Judgment assignment.** Text: “An assignee of a right represented by a judgment may become an assignee of record by filing with the clerk of the court which entered the judgment an acknowledgment of assignment of judgment.” Note: Debt buyers may also need a license under the Debt Collection Licensing Act (Fin. Code 100000 ff., not read).

## North Carolina (NC)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | D | [N.C.G.S. 1-234](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-234.html) | high | |
| How the lien is created | Indexed and recorded on the superior court clerk's judgment docket; other counties by transcript; effective against third parties from indexing | [N.C.G.S. 1-234](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-234.html) | high | |
| Lien duration (years) | 10 (from entry in the county where originally entered) | [N.C.G.S. 1-234](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-234.html) | high | |
| Judgment enforceable (years) | 10 (from entry) | [N.C.G.S. 1-47(1)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-47.html) | high | |
| Renewal / revival | One new action on the judgment within 10 years of entry; it does not continue the original lien (the new judgment gets its own lien) | [N.C.G.S. 1-47(1)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-47.html) | high | |
| Renewal keeps priority | no | [N.C.G.S. 1-47(1)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-47.html) | high | |
| Dormancy | **unknown** | — | medium | |
| Post-judgment interest basis | Legal rate 8% | [N.C.G.S. 24-1](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_24/GS_24-1.html) | high | |
| Pause: bankruptcy | Time the creditor is restrained by injunction, other order, appeal or statutory prohibition is not counted in the 10-year lien period (except against good-faith purchasers, creditors and mortgagees) | [N.C.G.S. 1-234](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-234.html) | medium | |
| Pause: appeal / supersedeas | Time restrained by an appeal is not counted in the 10-year lien period (not against good-faith purchasers, creditors or mortgagees) | [N.C.G.S. 1-234](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-234.html) | high | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | Instruments recorded before 2011-10-01: conclusively presumed satisfied as against creditors and purchasers 15 years after the last performance or maturity date, extendable once by affidavit; no expiry rule found for later instruments | [N.C.G.S. 45-37(b)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_45/GS_45-37.html) | high | |
| Tenancy by the entirety exists | yes | N.C.G.S. 41-56 ff. (recodified 2020, not read) | medium | |
| TBE: creditor of one spouse | Shield during marriage (lien springs on divorce or the debtor spouse surviving) | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | 35000 | [N.C.G.S. 1C-1601(a)(1)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1C/GS_1C-1601.html) | high | |
| Homestead declaration required | no | — | low | |
| HOA superpriority | No: an HOA claim of lien ranks after liens recorded before it (including first mortgages) and after taxes | [N.C.G.S. 47F-3-116(d)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_47F/GS_47F-3-116.html) | high | |
| Mechanic's lien: suit deadline | 180 days after the last furnishing of labor or materials at the site | [N.C.G.S. 44A-13(a)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_44A/GS_44A-13.html) | high | |
| Foreclosure surplus | Paid to those entitled if the trustee knows who they are; otherwise to the clerk of superior court | [N.C.G.S. 45-21.31(b)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_45/GS_45-21.31.html) | high | |
| Tax-sale surplus | Surplus paid to the clerk, who holds it until rights are established in a special proceeding (G.S. 1-339.71) if in doubt | [N.C.G.S. 105-374(q)](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_105/GS_105-374.html) | high | |
| Judgment assignment | Assignment valid against creditors and purchasers only from its entry on the margin of the judgment docket, signed by the owner (or attorney) and witnessed by the clerk | [N.C.G.S. 1-246](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_1/GS_1-246.html) | high | |

- **Lien method (D/R/C/E/X).** Text: “the clerk of superior court shall index and record the judgment on the judgment docket of the court of the county where the judgment was entered”
- **How the lien is created.** Text: “The judgment lien is effective as against third parties from and after the indexing of the judgment as provided in G.S. 1-233.”
- **Lien duration (years).** Text: “for 10 years from the date of the entry of the judgment under G.S. 1A-1, Rule 58, in the county where the judgment was originally entered”
- **Judgment enforceable (years).** Text: “Upon a judgment or decree of any court of the United States, or of any state or territory thereof, from the date of its entry.”
- **Renewal / revival.** Text: “No such action may be brought more than once, or have the effect to continue the lien of the original judgment.”
- **Renewal keeps priority.** Text: “or have the effect to continue the lien of the original judgment”
- **Dormancy.** Note: No dormancy concept; 10-year lien and limitation.
- **Post-judgment interest basis.** Text: “Legal rate is eight percent.”
- **Pause: bankruptcy.** Text: “the time during which the party recovering or owning such judgment shall be, or shall have been, restrained from proceeding thereon by an order of injunction, or other order, or by the operation of any appeal, or by a statutory prohibition, does not constitute any part of the 10 years aforesaid” Note: Whether the bankruptcy stay counts as a 'statutory prohibition' is for the buyer; the exclusion does not run against a purchaser, creditor or mortgagee in good faith.
- **Pause: appeal / supersedeas.** Text: “or by the operation of any appeal”
- **Pause: debtor absence.** Note: Not in 1-234.
- **Pause or effect: death.** Note: Not in 1-234.
- **Old mortgages (expiry of record).** Text: “It shall be conclusively presumed that the conditions of any security instrument recorded before October 1, 2011 ... have been complied with or the debts secured thereby paid ... from and after the expiration of 15 years”
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: Shield during marriage.
- **TBE: creditor of one spouse.** Note: From exemptions_proposed.yaml.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Text: “The debtor's aggregate interest, not to exceed thirty-five thousand dollars ($35,000) in value, in real property or personal property that the debtor or a dependent of the debtor uses as a residence” Note: $60,000 for an elderly surviving co-owner (exemptions_proposed.yaml).
- **Homestead declaration required.** Note: Claimed in the exemption proceeding (1C-1603, not read).
- **HOA superpriority.** Text: “A claim of lien filed under this section is prior to all liens and encumbrances on a lot except (i) liens and encumbrances, specifically including, but not limited to, a mortgage or deed of trust on the lot, recorded before the filing of the claim of lien”
- **Mechanic's lien: suit deadline.** Text: “No such action may be commenced later than 180 days after the last furnishing of labor or materials at the site of the improvement”
- **Foreclosure surplus.** Text: “Any surplus remaining ... shall be paid to the person or persons entitled thereto, if the person who made the sale knows who is entitled thereto. Otherwise, the surplus shall be paid to the clerk of the superior court” Note: No claim deadline found.
- **Tax-sale surplus.** Text: “the clerk shall hold the surplus until rights to it are established in a special proceeding pursuant to G.S. 1-339.71” Note: No claim deadline found.
- **Judgment assignment.** Text: “No assignment of judgment shall be valid at law to pass any property as against creditors or purchasers for a valuable consideration ... but from the entry of such assignment on the margin of the judgment docket opposite the said judgment”

## South Carolina (SC)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | D | [S.C. Code 15-35-810](https://www.scstatehouse.gov/code/t15c035.php) | high | |
| How the lien is created | Entry on the county book of abstracts of judgments and indexing (other counties by transcript); not a lien on constitutionally exempt property | [S.C. Code 15-35-810, 15-35-820](https://www.scstatehouse.gov/code/t15c035.php) | high | |
| Lien duration (years) | 10 (from date of the final judgment) | [S.C. Code 15-35-810](https://www.scstatehouse.gov/code/t15c035.php) | high | |
| Judgment enforceable (years) | 10 (from judgment) | [S.C. Code 15-35-810; 15-3-600](https://www.scstatehouse.gov/code/t15c003.php) | medium | |
| Renewal / revival | None found (not renewable) | — | low | |
| Renewal keeps priority | not applicable | — | low | |
| Dormancy | **unknown** | — | low | |
| Post-judgment interest basis | Prime rate + 4% | S.C. Code 34-31-20(B) | medium | |
| Pause: bankruptcy | **unknown** | — | low | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | **unknown** | — | low | |
| Tenancy by the entirety exists | no | — | medium | |
| TBE: creditor of one spouse | not applicable | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | 80125 | S.C. Code 15-41-30(A)(1) | medium | |
| Homestead declaration required | no | — | low | |
| HOA superpriority | **unknown** | — | low | |
| Mechanic's lien: suit deadline | Suit and lis pendens within 6 months after the claimant last furnished labor or materials | [S.C. Code 29-5-120(A)](https://www.scstatehouse.gov/code/t29c005.php) | high | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | Overage (after municipal tax liens) belongs to the owner of record just before the redemption period ends; payable 90 days after the deed; escheats 5 years after the tax sale if not claimed or assigned | [S.C. Code 12-51-130](https://www.scstatehouse.gov/code/t12c051.php) | high | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “in which the judgment or transcript thereof is entered upon the book of abstracts of judgments and duly indexed”
- **How the lien is created.** Text: “the lien to begin from the time of such entry on the book of abstracts and indices”
- **Lien duration (years).** Text: “to continue for a period of ten years from the date of such final judgment or decree”
- **Judgment enforceable (years).** Text: “An action for relief not provided for in this chapter must be commenced within ten years after the cause of action shall have accrued.” Note: Case law treats 10 years as the end of enforceability with no renewal (not read here).
- **Renewal / revival.** Note: sol_proposed.yaml and research notes say no renewal; no statute or case read in this pass.
- **Renewal keeps priority.** Note: No renewal.
- **Dormancy.** Note: Not found.
- **Post-judgment interest basis.** Note: From sol_proposed.yaml; not read.
- **Pause: bankruptcy.** Note: Not found.
- **Pause: appeal / supersedeas.** Note: Not found.
- **Pause: debtor absence.** Note: Not found.
- **Pause or effect: death.** Note: Not found.
- **Old mortgages (expiry of record).** Note: Not researched.
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: None.
- **TBE: creditor of one spouse.** Note: No TBE.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml (eff. 2026-07-01); not re-read.
- **Homestead declaration required.** Note: From exemptions_proposed.yaml (unverified).
- **HOA superpriority.** Note: Not researched.
- **Mechanic's lien: suit deadline.** Text: “Unless a suit for enforcing the lien is commenced and notice of pendency of the action is filed within six months after the person desiring to avail himself of it ceases to labor on or furnish labor or material for the building or structure, the lien must be dissolved.”
- **Foreclosure surplus.** Note: Not researched.
- **Tax-sale surplus.** Text: “If neither claimed nor assigned within five years of date of public auction tax sale, the overage shall escheat to the general fund of the governing body.”
- **Judgment assignment.** Note: Not researched.

## Pennsylvania (PA)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | D | [42 Pa.C.S. 4303(a)](https://www.palegis.us/statutes/consolidated/view-statute?txtType=HTM&ttl=42&div=0&chapter=43&section=3&subsctn=0) | high | |
| How the lien is created | Entry of record with the common pleas clerk (prothonotary) of the county where the land lies; other counties by transfer | [42 Pa.C.S. 4303(a); Pa.R.C.P. 3002](https://www.palegis.us/statutes/consolidated/view-statute?txtType=HTM&ttl=42&div=0&chapter=43&section=3&subsctn=0) | high | |
| Lien duration (years) | 5 (from entry in the judgment index) | [Pa.R.C.P. 3023(c)](https://www.courtrules.net/pennsylvania/pennsylvania-civil-procedure/rule-3023) | medium | |
| Judgment enforceable (years) | 20 (from entry) | [42 Pa.C.S. 5529(a)](https://www.palegis.us/statutes/consolidated/view-statute?txtType=HTM&ttl=42&div=0&chapter=55&section=29&subsctn=0) | high | |
| Renewal / revival | Revive the lien by praecipe for writ of revival or agreement (Pa.R.C.P. 3025 ff.); action for revival of a judgment lien on real property within 5 years | [42 Pa.C.S. 5526(1); Pa.R.C.P. 3025](https://www.palegis.us/statutes/consolidated/view-statute?txtType=HTM&ttl=42&div=0&chapter=55&section=26&subsctn=0) | medium | |
| Renewal keeps priority | yes | [Pa.R.C.P. 3025-3031.1; Tsokas v. Joobeen (Phila. C.P. 2010)](https://www.nolo.com/legal-encyclopedia/judgment-liens-pennsylvania-46854.html) | medium | |
| Dormancy | Lien not revived within 5 years loses its place against later interests | [Pa.R.C.P. 3023](https://www.nolo.com/legal-encyclopedia/judgment-liens-pennsylvania-46854.html) | medium | |
| Post-judgment interest basis | Lawful rate (6% under 41 P.S. 202, not read) from verdict or judgment | [42 Pa.C.S. 8101](https://www.palegis.us/statutes/consolidated/view-statute?txtType=HTM&ttl=42&div=0&chapter=81&section=1&subsctn=0) | medium | |
| Pause: bankruptcy | **unknown** | — | low | |
| Pause: appeal / supersedeas | **unknown** | — | low | |
| Pause: debtor absence | **unknown** | — | low | |
| Pause or effect: death | **unknown** | — | low | |
| Old mortgages (expiry of record) | **unknown** | — | low | |
| Tenancy by the entirety exists | yes | — | medium | |
| TBE: creditor of one spouse | Shield: not reachable for one spouse's sole debt | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | none | 42 Pa.C.S. 8123 ($300 wildcard only) | medium | |
| Homestead declaration required | not applicable | — | medium | |
| HOA superpriority | Limited: in a judicial sale, 6 months of common-expense assessments are divested only to the extent paid from sale proceeds; other unpaid assessments survive in full (planned communities; condominiums under 68 Pa.C.S. 3315 not read) | [68 Pa.C.S. 5315(b)(2)](https://www.palegis.us/statutes/consolidated/view-statute?txtType=HTM&ttl=68&div=0&chapter=53&section=15&subsctn=0) | high | |
| Mechanic's lien: suit deadline | Action to obtain judgment within 2 years after filing the claim (extendable only by the owner in writing); verdict or judgment within 5 years of filing | [49 P.S. 1701](https://andersonkill.com/wp-content/uploads/2023/09/PublicationID_3131_23-05-CIA-Mechanics-Lien-v02-r01.pdf) | medium | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | **unknown** | 72 P.S. 5860.205 (not read) | low | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “shall be a lien upon real property ... when it is entered of record in the office of the clerk of the court of common pleas of the county where the real property is situated”
- **How the lien is created.** Text: “when it is entered of record in the office of the clerk of the court of common pleas of the county where the real property is situated”
- **Lien duration (years).** Text: “The lien shall continue for five years from the date the judgment was entered in the judgment index unless the judgment is sooner discharged or the lien is sooner revived.” Note: Rule text from search results quoting the rule; pacodeandbulletin.gov not read.
- **Judgment enforceable (years).** Text: “An execution against personal property must be issued within 20 years after the entry of the judgment upon which the execution is to be issued.” Note: Against real property the limit is the 5-year lien with revival.
- **Renewal / revival.** Text: “(1) An action for revival of a judgment lien on real property.” Note: 5526 text read (five year limitation); rule procedure from secondary sources.
- **Renewal keeps priority.** Note: Secondary sources: revival within 5 years keeps priority; a lapsed lien revived later ranks behind intervening liens.
- **Dormancy.** Note: Secondary source.
- **Post-judgment interest basis.** Text: “a judgment for a specific sum of money shall bear interest at the lawful rate from the date of the verdict or award”
- **Pause: bankruptcy.** Note: Not researched.
- **Pause: appeal / supersedeas.** Note: Not researched.
- **Pause: debtor absence.** Note: Not researched.
- **Pause or effect: death.** Note: Not researched.
- **Old mortgages (expiry of record).** Note: No statute found; Pennsylvania relies on a common-law 20-year presumption of payment (not verified).
- **Tenancy by the entirety exists.** Note: exemptions_proposed.yaml: Shield.
- **TBE: creditor of one spouse.** Note: From exemptions_proposed.yaml (case law, not read).
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Note: Same as config/exemptions_proposed.yaml (kind none).
- **Homestead declaration required.** Note: No homestead.
- **HOA superpriority.** Text: “that come due during the six months immediately preceding the date of a judicial sale of a unit in an action to enforce collection of a lien against a unit by a judicial sale, only to the extent that the six months' unpaid assessments are paid out of the proceeds of the sale”
- **Mechanic's lien: suit deadline.** Note: Secondary sources; statute text not reached.
- **Foreclosure surplus.** Note: Sheriff's schedule of distribution (Pa.R.C.P. 3136) not read.
- **Tax-sale surplus.** Note: Real Estate Tax Sale Law overplus rules not read.
- **Judgment assignment.** Note: Not researched.

## West Virginia (WV)

| Rule | Draft value | Citation | Confidence | Buyer: OK / change |
|---|---|---|---|---|
| Lien method (D/R/C/E/X) | R | [W. Va. Code 38-3-6, 38-3-7, 38-3-5](https://code.wvlegislature.gov/38-3-7/) | high | |
| How the lien is created | Judgment is a lien from its date; against good-faith purchasers only after an authenticated abstract is docketed in the county clerk's judgment docket | [W. Va. Code 38-3-6, 38-3-5](https://code.wvlegislature.gov/38-3-6/) | high | |
| Lien duration (years) | 10 (from judgment date (against purchasers who buy after 10 years), extended by executions issued and filed) | [W. Va. Code 38-3-7](https://code.wvlegislature.gov/38-3-7/) | high | |
| Judgment enforceable (years) | 10 (from judgment date, then the return day of the last unsatisfied execution) | [W. Va. Code 38-3-18(a)](https://code.wvlegislature.gov/38-3-18/) | high | |
| Renewal / revival | Issue execution within 10 years and file it with the county clerk; further executions within 10 years of the last return day; scire facias or action within the same periods | [W. Va. Code 38-3-18(a), (c); 38-3-7](https://code.wvlegislature.gov/38-3-18/) | high | |
| Renewal keeps priority | **unknown** | — | low | |
| Dormancy | **unknown** | — | medium | |
| Post-judgment interest basis | Fifth Federal Reserve District secondary discount rate on January 2 of the judgment year + 2 points, floor 4%, cap 9%, fixed for the judgment; set yearly by the Supreme Court administrative office | [W. Va. Code 56-6-31](https://code.wvlegislature.gov/56-6-31/) | high | |
| Pause: bankruptcy | Time during which the right to execution is suspended by the judgment's terms or by legal process is omitted from the 10-year computation | [W. Va. Code 38-3-19](https://code.wvlegislature.gov/38-3-19/) | medium | |
| Pause: appeal / supersedeas | Same 38-3-19 exclusion applies to suspension by legal process (e.g. a supersedeas) | [W. Va. Code 38-3-19](https://code.wvlegislature.gov/38-3-19/) | medium | |
| Pause: debtor absence | 38-3-19 applies the general limitation exceptions of ch. 55, art. 2, ss. 15-18 to judgments | [W. Va. Code 38-3-19](https://code.wvlegislature.gov/38-3-19/) | medium | |
| Pause or effect: death | Action or scire facias against a decedent's personal representative within 5 years from the representative's qualification | [W. Va. Code 38-3-18(c)](https://code.wvlegislature.gov/38-3-18/) | high | |
| Old mortgages (expiry of record) | **unknown** | — | low | |
| Tenancy by the entirety exists | no | [W. Va. Code 36-1-19](https://code.wvlegislature.gov/36-1-19/) | medium | |
| TBE: creditor of one spouse | not applicable | — | medium | |
| Community property state | no | — | medium | |
| Homestead exemption | 5000 | [W. Va. Code 38-9-1](https://code.wvlegislature.gov/38-9-1/) | high | |
| Homestead declaration required | no | [W. Va. Code 38-9-1](https://code.wvlegislature.gov/38-9-1/) | medium | |
| HOA superpriority | Yes, limited: 6 months of budgeted common-expense assessments before the enforcement action rank ahead of the first security interest | [W. Va. Code 36B-3-116(b)](https://code.wvlegislature.gov/36B-3-116/) | high | |
| Mechanic's lien: suit deadline | Action in circuit court within 6 months after filing the notice of lien | [W. Va. Code 38-2-34(a)](https://code.wvlegislature.gov/38-2-34/) | high | |
| Foreclosure surplus | **unknown** | — | low | |
| Tax-sale surplus | Former owner, heirs or assigns may claim the surplus by filing in circuit court within 2 years after confirmation of the sale; then to the general school fund (Auditor/deputy commissioner sales under 11A-3-45 and -48) | [W. Va. Code 11A-3-65](https://code.wvlegislature.gov/11A-3-65/) | high | |
| Judgment assignment | **unknown** | — | low | |

- **Lien method (D/R/C/E/X).** Text: “No judgment shall be a lien as against a purchaser of real estate for valuable consideration without notice, unless it be docketed according to the fifth section of this article, in the county wherein such real estate is” Note: Lien exists from the judgment date (38-3-6) but binds good-faith buyers only once an abstract is docketed by the county clerk (the land-records office).
- **How the lien is created.** Text: “Every judgment for money rendered in this state, other than by confession in vacation, shall be a lien on all the real estate of or to which the defendant in such judgment is or becomes possessed or entitled, at or after the date of such judgment”
- **Lien duration (years).** Text: “nor shall such judgment, though it be docketed as aforesaid, be a lien, after ten years from its date as against such a purchaser who purchases after such ten years, unless within such ten years an execution shall have issued on such judgment and such execution or a copy thereof be filed in the office of such clerk”
- **Judgment enforceable (years).** Text: “On a judgment, execution may be issued within ten years after the date thereof. Where execution issues within ten years as aforesaid, other executions may be issued on such judgment within ten years from the return day of the last execution issued thereon”
- **Renewal / revival.** Text: “within ten years from the return day of the last execution issued thereon on which there is no return by an officer, or which has been returned unsatisfied” **Sources disagree:** sol_proposed.yaml says 'Lien 10 yrs from entry; renewable 10 (38-3-7)'; the statute renews by issuing and filing executions, with no fixed number of renewals.
- **Renewal keeps priority.** Note: Not stated.
- **Dormancy.** Note: No dormancy concept; execution periods instead.
- **Post-judgment interest basis.** Text: “the rate of post-judgment interest on judgments and decrees for the payment of money is two percentage points above the Fifth Federal Reserve District secondary discount rate in effect on January 2, of the year in which the judgment or decree is entered: Provided, That the rate of post-judgment interest may not exceed nine percent per annum or be less than four percent per annum.”
- **Pause: bankruptcy.** Text: “any time during which the right to sue out execution on the judgment is suspended by the terms thereof, or by legal process, shall be omitted from the computation” Note: Whether a bankruptcy stay is 'legal process' here is for the buyer.
- **Pause: appeal / supersedeas.** Text: “suspended by the terms thereof, or by legal process”
- **Pause: debtor absence.** Text: “and sections fifteen, sixteen, seventeen and eighteen, article two, chapter fifty-five of this code shall apply” Note: Sections 55-2-15 to -18 (disability, absence, obstruction) not read.
- **Pause or effect: death.** Text: “if such action, suit or scire facias be against the personal representative of a decedent, it shall be brought within five years from the qualification of such representative”
- **Old mortgages (expiry of record).** Note: Not researched.
- **Tenancy by the entirety exists.** Text: “When any joint tenant or tenant by the entireties ... shall die, his share shall descend or be disposed of as if he had been a tenant in common.” Note: Survivorship abolished unless the instrument expressly provides it (36-1-20, not read); exemptions_proposed.yaml: None.
- **TBE: creditor of one spouse.** Note: No TBE survivorship by default.
- **Community property state.** Note: General knowledge.
- **Homestead exemption.** Text: “owning a homestead shall by operation of law have a homestead exemption therein to the value of $5,000” Note: $35,000 applies in bankruptcy only (38-10-4).
- **Homestead declaration required.** Text: “shall by operation of law have a homestead exemption” **Sources disagree:** sol_proposed.yaml says '$5,000 (38-9-1, reported)' and earlier drafts implied a declaration; the text read says 'by operation of law'. Later sections of art. 9 not read.
- **HOA superpriority.** Text: “The lien is also prior to all security interests described in clause (ii) above to the extent of the common expense assessments based on the periodic budget adopted by the association ... during the six months immediately preceding institution of an action to enforce the lien.” Note: Applies to common interest communities under the WV UCIOA; older condominium regimes not checked.
- **Mechanic's lien: suit deadline.** Text: “Unless an action to enforce any lien authorized by this article is commenced in a circuit court within six months after the person desiring to avail himself or herself of the court has filed his or her notice in the clerk's office ... the lien shall be discharged”
- **Foreclosure surplus.** Note: Not researched.
- **Tax-sale surplus.** Text: “if his or their claim be filed in the circuit court of the county in which the land is situated within two years after the date of confirmation of said sale” Note: Sheriff's tax lien sales are under other sections (not read).
- **Judgment assignment.** Note: Not researched.
