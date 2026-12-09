# State rule tables: West and Pacific states (AK, AZ, HI, NV, OR, WA)

Research notes for the draft fragments of `config/state_rules_proposed.yaml` (26 rule keys per state). All sources were accessed on 2026-12-05. Nothing here is approved: every rule has `approved_by: null` and waits for the buyer.

Every `quote` in the fragments was checked by script against the statute text downloaded in this session, after whitespace and quote-mark normalization. No mirror was needed: all quotes are from official legislature hosts.

## Summary

Counts are of the 26 rules per state. "Null values" counts rules whose `value` is null.

| State | High | Medium | Low | Null values | Main source |
|---|---|---|---|---|---|
| AK | 15 | 7 | 4 | 5 | akleg.gov (print view) |
| AZ | 15 | 7 | 4 | 6 | azleg.gov |
| HI | 14 | 5 | 7 | 7 | data.capitol.hawaii.gov |
| NV | 18 | 4 | 4 | 3 | leg.state.nv.us |
| OR | 16 | 6 | 4 | 3 | oregonlegislature.gov |
| WA | 17 | 4 | 5 | 4 | lawfilesext.leg.wa.gov |

## Alaska

**Sources read**, all on the official Alaska Legislature host (https://www.akleg.gov/basis/statutes.asp, print view by section range):
- Judgments and execution: AS 09.30.010-.070, 09.35.010-.110.
- Limitations: AS 09.10.010-.240 (09.10.040, .130, .170).
- Exemptions: AS 09.38.010-.115 (homestead, 09.38.015 burial plot and cemetery land, 09.38.100 entireties, 09.38.115 indexing).
- Property: AS 34.15.110-.160 (tenancy by the entirety), 34.77 (opt-in community property), 34.08.470 (common interest community lien), 34.35.050-.120 (mechanics' liens), 34.20.070-.100 (deed of trust sales).
- Tax foreclosure: AS 29.45.440-.500. Federal liens: AS 40.19.
- robots.txt: `User-agent: *` is allowed with `Content-Signal: ... use=reference`; crawler bots (ClaudeBot, GPTBot and others) are disallowed. Reads here were a handful of user-directed fetches, not crawling.

**Not reached**
- 8 AAC 95.030 (the regulation setting the adjusted $72,900 homestead amount) was not read.
- Alaska Civil Rule 69 (execution) and AS 13.16.505 (probate) were not read.
- Anchorage Municipal Code Title 14 (administrative hearing office) was seen only as search snippets on ecode360.

**Open questions for the approver**
- Is there an outer limit on execution? 09.30.010 lets the court allow execution after the 10-year lien ends, and recording that order creates a new lien "from the date of recording". Does the new lien keep any of the old rank?
- The statute text says the homestead cap is $54,000; 72,900 comes from the regulation via 09.38.115. Please confirm the current figure.
- Does 09.10.170 (stay by "statutory prohibition") reach a bankruptcy stay, and does any tolling rule reach the lien period itself?

## Arizona

**Sources read**, all on https://www.azleg.gov/ars/ (one page per section), accessed 2026-12-05. azleg.gov's robots.txt sets `Crawl-delay: 120`, so pages were fetched one at a time, 121 seconds apart.
- Title 12: 12-501, 12-502, 12-1551, 12-1611, 12-1612, 12-1613.
- Title 25: 25-211, 25-215.
- Title 33: 33-431, 33-812, 33-816, 33-961, 33-962, 33-963, 33-964, 33-967, 33-998, 33-1031, 33-1032, 33-1101, 33-1102, 33-1103, 33-1129, 33-1256, 33-1807.
- Title 42: 42-18236, 42-18303. Title 44: 44-1201.
- Session law: Laws 2026, ch. 256 (HB 2780, "judicial foreclosure; excess proceeds sale"), https://www.azleg.gov/legtext/57leg/2R/laws/0256.htm. It amends 42-18201, 42-18204 and 42-18233 to 42-18236 and was approved by the governor on June 22, 2026.

**Not reached**
- 33-729 and 33-730 (purchase-money exceptions to the judgment lien), 12-548 (contract limitation period), title 14 probate claims and the civil appellate supersedeas rules were not read.
- 42-11109 (religious property tax exemption) was seen only in search results. Title 10 religious corporation provisions were not read.
- Phoenix City Code was not researched, so admin_judgment_assignment is null.
- Case law was not read.

**Open questions for the approver**
- The lien runs "ten years after the date it is given" (33-964(A)) but arises only on recording. A late recording therefore shortens it. Is that the intended reading?
- Old judgments: those entered on or before 2013-08-02 and not renewed by 2018-08-02 cannot be executed or renewed by affidavit (12-1551(D), 12-1612(A)).
- Homestead: before 2022-01-01 the lien did not attach to the homestead (33-964(G)). From then on, recorded judgments attach, junior to consensual liens that existed by 2021-12-31 (33-964(H)).
- Homestead amount: the statute says $400,000 with yearly CPI adjustment from 2024 (33-1101(D)). 425,200 is kept from exemptions_proposed.yaml, and no official adjusted figure was found. Recorded as a `disagreement`.
- Renewal priority: 12-1613(C) says the lien is "continued" once a certified copy of the renewal affidavit is recorded. Priority is not mentioned, and neither is a copy recorded after the original 10 years end.
- Does 12-501 (debtor absence, "this chapter" = title 12, ch. 5) extend the 12-1551 execution period, which is in ch. 9?
- Tax liens: HB 2780 (2026) text shows the amended 42-18204 and 42-18236, but the session-law page does not mark the changes, and the effective date was not confirmed. When no excess-proceeds sale is requested, the lienholder gets a treasurer's deed (42-18204(A)(1)); the text read does not say whether the owner receives any surplus then.
- TBE coded false (medium): 33-431 does not provide for it, but no express abolition was read.

## Hawaii

**Sources read**, all on https://data.capitol.hawaii.gov/hrscurrent/ (the official HRS host; www.capitol.hawaii.gov returned 403 to automated reads):
- HRS 636-1, -3, -4, -5, -11, -15, -16; 657-1, -5, -6, -13, -18 to -23; 478-3; 651-91, -92, -93, -96, -121; 509-2; 507-43, -47; 514B-146; 667-3, -5, -31, -101, -102; 505-1 to -4; 419-1, -3, -5; 441-11.
- Web search only: Honolulu, Maui and Kauai tax-sale surplus pages and a published Honolulu surplus notice.

**Not reached**
- County real property tax ordinances (tax-sale surplus is county law). Not read, so `tax_sale_surplus` is null.
- HRS ch. 501 (Land Court registration of judgments), ch. 421J (planned community associations), Sawada v. Endo (1977).

**Open questions for the approver**
- After a 657-5 extension, must the extension order be recorded at the Bureau of Conveyances to keep the lien? 636-3 only says the lien lasts while the judgment is "in force".
- 657-19 tolls only for court injunctions. Does it cover a bankruptcy stay?
- Federal judgments from districts other than Hawaii are not named in 636-3.

## Nevada

**Sources read**, all on https://www.leg.state.nv.us/NRS/ (full chapter pages): NRS ch. 11, 17, 21, 40, 106, 107, 108, 111, 115, 116, 117, 123, 361. Sections relied on: 17.130, 17.140, 17.150, 17.214; 11.190, 11.300, 11.310, 11.350; 21.010, 21.090; 40.462; 106.240; 108.233, 108.825-.837; 115.010, 115.020; 116.3116; 123.050, 123.220; 361.132, 361.610.

**Not reached**
- NRS 361.585(4) (the list of excess-proceeds claimants) was not read.
- NRS 649 (collection agencies), NRS 82/84 (nonprofit and corporation sole) and Las Vegas or Clark County code were not read.
- Case law on renewal timing and HOA foreclosure (SFR Investments) was not read.

**Open questions for the approver**
- What is the effect of a lien recorded without the 17.150(4) affidavit of judgment? The statute does not say.
- Does a renewal keep the original priority? 17.150 says the lien "is continued each time the judgment ... is renewed".
- Is a bankruptcy stay "action of the court" (17.150) or a "statutory prohibition" (11.350)?
- Is a recorded judgment lien a "recorded encumbrance" under 11.310(2)(b), which shields a decedent's real estate if no letters issue within 3 years?
- Tax-sale excess: the county keeps $300 plus 10% of the next $10,000 (361.610(3)). Is this affected by Tyler v. Hennepin County?
- Tenancy by the entirety: no NRS provision found either way. It is coded false with low confidence.

## Oregon

**Sources read**, all on https://www.oregonlegislature.gov/bills_laws/ors/ (2025 edition chapter pages): ORS ch. 12, 18, 24, 82, 86, 87, 88, 93, 94, 97, 100, 275, 293, 312. Sections relied on: 18.150, 18.152, 18.154, 18.165, 18.180, 18.182, 18.205, 18.395; 12.070, 12.150, 12.190; 24.105, 24.115; 82.010; 86.794; 87.055, 87.806; 88.110; 93.180; 94.709; 97.675; 100.450; 293.231; 312.530, 312.540.

**Not reached**
- The State Court Administrator's published indexed homestead amount ($158,300 per exemptions_proposed) was not read.
- ORS 97.660 current text (amended by 2021 c.296) was seen only in search snippets.
- Portland City Code and case law on creditors of one tenant by the entirety were not read.

**Open questions for the approver**
- Lien method is coded D (county of entry) with other counties by recording (R). Is one code acceptable, or should the schema allow D/R?
- How does a federal district-court judgment get a lien? ORS 24.115 (foreign judgment filing) covers "a court of the United States". Can it also be recorded directly under 18.152?
- Condominium lien priority over a first mortgage after 90 days' notice (100.450(7)): the text read states no dollar or month cap.
- Tax foreclosure surplus law (312.530-.560) is new (2025 c.475). Older county sales may follow prior law.

## Washington

**Sources read**, all on https://lawfilesext.leg.wa.gov/Law/RCW/ (official per-section RCW files). https://app.leg.wa.gov/robots.txt disallows all agents (`Disallow: /`), so the usual RCW pages were not fetched. Sections: 4.16.020, .180, .230; 4.56.090, .100, .110, .190, .200, .210; 6.13.010, .030, .040, .090; 6.17.020, .040; 7.28.300; 19.16.500; 26.16.030, .200; 60.04.141; 60.68.015, .025; 61.24.080; 64.34.364; 64.38.100; 64.90.485; 68.20.110, .120; 68.24.220; 84.64.080.

**Not reached**
- RCW 19.52.020 (default judgment rate), RCW 11.40 (claims against estates), RCW 4.16.040 (foreclosure limitation), RCW 24.12 (corporations sole).
- Seattle Municipal Code (citation penalties): only Hearing Examiner orders seen in search results, which say unpaid penalties are "referred to a collection agency".

**Open questions for the approver**
- Lien method is coded D, but against a homestead the lien attaches only to value over the exemption, and only from recording with the county recording officer (6.13.090). Should that be captured as a separate rule?
- Does a 6.17.020(3) extension keep the lien's original priority ("continues in force", 4.56.210(3))?
- Which HOA lien statute applies (64.90 WUCIOA vs 64.34 condominium vs 64.38) depends on community date and opt-in.
- exemptions_proposed.yaml has `declaration_required: null` for WA. The statute makes the homestead automatic for occupied homes (6.13.040(1)) and requires a declaration only for unoccupied land.
