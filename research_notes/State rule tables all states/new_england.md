# State rule tables: New England (CT, MA, ME, NH, RI, VT)

Research for the draft rule fragments (26 keys per state), done 2026-12-05. These are drafts for the buyer to approve. Every rule has `approved_by: null`. The fragments are in the session scratchpad (`sr/frag/<ST>.yaml`) and pass `check_frag.py`. Every quote in CT, MA, ME, RI and VT was checked by script against the statute text downloaded that day. NH is the exception (see below).

## Summary of lien method codes

| State | Code | Basis |
|---|---|---|
| CT | R | Judgment lien certificate recorded in the town clerk's land records (52-380a). This is a recorded certificate, not Ohio's court-clerk certificate, so it is coded R. |
| MA | X | No judgment lien. Land is reached by attachment recorded in the registry of deeds (c. 223 s. 63) or by taking on execution (c. 236 s. 4). E is arguable. |
| ME | E | The lien arises only when the execution is filed in the registry of deeds within 3 years (14 M.R.S. 4651-A). |
| NH | X | No judgment lien. Land is reached by attachment with the register of deeds (RSA 511:3, 511:55) and by levy of execution (RSA 529). |
| RI | E | Filing the execution with the land evidence records is the levy (9-26-14, -15). 9-26-33 calls it a lien for 20 years from judgment. **This differs from sol_proposed.yaml, which says X.** |
| VT | R | A certified copy of the judgment is recorded in the town land records (12 V.S.A. 2901, 2904). |

In five of the six states (all but MA and NH), scope is the town or the registry district, not the county.

## Connecticut

**Sources read** (accessed 2026-12-05, official site, current edition):
- Chapter 906, postjudgment procedures: https://www.cga.ct.gov/current/pub/chap_906.htm (52-350a ff., 52-352b, 52-355a, 52-380a to 52-380h, with annotations)
- Chapter 926, statute of limitations: https://www.cga.ct.gov/current/pub/chap_926.htm (52-590, 52-594, 52-598)
- Chapter 673, interest: https://www.cga.ct.gov/current/pub/chap_673.htm (37-3a, 37-3b)
- Chapter 828, Common Interest Ownership Act: https://www.cga.ct.gov/current/pub/chap_828.htm (47-258)
- Chapter 846, mortgages: https://www.cga.ct.gov/current/pub/chap_846.htm (49-13a, 49-27, 49-28)
- Chapter 847, liens: https://www.cga.ct.gov/current/pub/chap_847.htm (49-32a, 49-39)
- Chapter 204, local levy and collection of taxes: https://www.cga.ct.gov/current/pub/chap_204.htm (12-157)
- Chapter 205, municipal tax liens: https://www.cga.ct.gov/current/pub/chap_205.htm (12-195h)
- Chapter 98, municipal powers: https://www.cga.ct.gov/current/pub/chap_098.htm (7-152c)
- Chapter 598, religious corporations: https://www.cga.ct.gov/current/pub/chap_598.htm

**Access problems:**
- cga.ct.gov sends an incomplete TLS chain, so plain curl failed. The WebFetch tool got a 503.
- Fix: the missing GoDaddy G2 intermediate was fetched from certs.godaddy.com and added to a local CA bundle. TLS verification stayed on.
- Justia, FindLaw and syfert returned 403 to curl. FindLaw was read once through WebFetch (current as of 2025-01-01), but no quote in the file comes from it.

**Open questions for the buyer:**
- Is 37-3a post-judgment interest discretionary ("may be recovered")? That is case law, not read.
- Does 52-590 (absence tolling, capped at 7 years) reach the 52-598 execution periods?
- Federal judgments: the only authority found is the 52-380a annotation citing 78 Conn. App. 305 (procedures apply to federal liens under 28 U.S.C. 1962). The case was not read.
- Municipal tax liens can be assigned (12-195h). No statute was found on assigning 7-152c citation judgments.
- exemptions_proposed.yaml cites the homestead as 52-352b(t). The current number is (21). The amount matches.

## Massachusetts

**Sources read** (accessed 2026-12-05). Each section was read on https://malegislature.gov/Laws/GeneralLaws/Chapter{N}/Section{S}, which redirects to the Part/Title URL:
- c. 223 ss. 42, 62, 63, 114A
- c. 235 ss. 8, 17, 19, 20, 34
- c. 236 ss. 1-6, 12
- c. 260 ss. 9, 10, 20, 33
- c. 209 s. 1; c. 188 ss. 1, 3; c. 183A s. 6; c. 183 s. 27
- c. 254 ss. 5, 11; c. 231 ss. 6B, 6C
- c. 60 ss. 52, 64, 64A; c. 40U ss. 1-23
- c. 36 ss. 24, 25; c. 204 s. 12; c. 67 s. 54

**Not reached or not researched:** c. 197 (estate claims), c. 231 s. 6I, Boston ordinances, and a judgment-assignment rule.

**Open questions for the buyer:**
- **Homestead amount.** The current c. 188 s. 1 text defines the declared homestead exemption as **$1,000,000**. exemptions_proposed.yaml and sol_proposed.yaml say $500,000. The amending act was not traced. The automatic $125,000 matches.
- Should MA be X or E? I chose X: a deposited execution copy starts a levy, not a standing lien.
- Does c. 36 s. 24 ("any other federal lien") cover a private party's federal judgment?
- Fines under c. 40U become tax-bill assessments, and tax titles can be assigned at auction (c. 60 s. 52). Does that make the fine component assignable?
- c. 60 s. 64A changed in 2025: the election period went from 14 to 30 days (St. 2025, c. 14, s. 23, effective 2025-08-05).

## Maine

**Sources read** (accessed 2026-12-05). Official site https://legislature.maine.gov/statutes/{T}/title{T}sec{S}.html; the pages say data was extracted 2026-10-05:
- 14 M.R.S. 864, 866, 1602-C, 4422, 4651-A, 4652, 6104, 6324
- 10 M.R.S. 3255
- 33 M.R.S. 1603-116, 1902, 1903
- 36 M.R.S. 943-C
- 13 M.R.S. 1141, 1143, 1301

**Not researched:** judgment assignment, Title 18-C death rules, Portland ordinances, Title 13 religious-society chapters (searched by web only), and the CPI-adjusted 4422 figures (the Supreme Judicial Court publication was not read).

**Open questions for the buyer:**
- **Lien term.** Execution liens created on or after 2020-09-01 last **10 years**, renewable once for 10 (4651-A(9-A), P.L. 2019 c. 622). Liens from 2001-2020 last 20 years. This settles the gap left in sol_proposed.yaml.
- A lien is void if the debtor is not sent notice within 20 days (4651-A(5)). Recorded data alone may not show this.
- Homestead stays a conflict. Statute base amounts are $80,000 / $160,000, with the higher amount for 60+ or disabled debtors, CPI-adjusted every 3 years from 2024. NCLC's tiers ($94,300 / $188,550, minor dependents in the higher tier) do not match the statute's grouping: minor dependents fall in paragraph A. Paragraph E caps the exemption at the amount in force when the lien was recorded.
- Does 4651-A reach executions of a federal court in Maine? Its text says "a court of this State".
- Does 14 M.R.S. 866 "insolvency proceedings" include federal bankruptcy?

## New Hampshire

**Sources read** (accessed 2026-12-05). Official site https://gc.nh.gov/rsa/html/..., read **only through the WebFetch tool**:
- RSA 511 (chapter, 511:3, 511:46, 511:55)
- RSA 527 (chapter), RSA 529 (chapter), RSA 508 (chapter)
- RSA 336:1, 480:1, 356-B:46, 447:9, 447:10
- RSA 454-B (chapter), 80:88, 479 (chapter), 306 (chapter)

**Access problems:**
- gc.nh.gov (formerly gencourt.state.nh.us) drops direct connections from curl and Python ("empty reply").
- Justia and lawserver returned 403/404.
- WebFetch returns only short extracts (under 125 characters) and summaries, so **every NH quote is an extract I could not check against full text**. All NH rules are therefore medium or low. A human should re-read the quoted sections before approval.

**Not found or not researched:** a foreclosure-surplus statute (none in RSA 479 per the tool), judgment assignment, municipal administrative judgments, and bankruptcy tolling.

**Open questions for the buyer:**
- The 356-B:46 six-month condo priority depends on notice conditions that were summarised, not quoted.
- Does RSA 306:7 (church consent to convey church lands) limit an execution sale?
- RSA 480:1 now says $400,000 and requires 12 months' residence. It matches exemptions_proposed.yaml.

## Rhode Island

**Sources read** (accessed 2026-12-05). Official site https://webserver.rilegislature.gov/Statutes/TITLE{T}/{CH}/{S}.htm:
- 9-1-17, -18, -19, -21
- 9-21-10; 9-25 index, 9-25-2, -3, -20
- 9-26 index, 9-26-4, -4.1, -14, -15, -27, -30, -31, -33
- 34-11-22; 34-26-7; 34-28-10; 34-34-1; 34-36.1-3.16
- 44-9 index, 44-9-8.2, -12, -18, -24, -30, -34, -37

**Not found or not researched:**
- A surplus rule for ordinary collector's tax sales or foreclosure of redemption (only 44-9-37, sale without foreclosure, holds surplus for 5 years).
- Post-Tyler amendments (none seen in the sections read).
- A religious-property statute (web search found only the general nonprofit rule, 7-6-49, not read).
- Judgment assignment and Providence ordinances.

**Open questions for the buyer:**
- Should RI be E rather than X? (See the table.)
- A levy against one spouse in entireties property is excluded from the 20-year discharge (9-26-33). How long does such a levy last?
- **New rule:** from 2026-01-01, no execution may be filed against a principal residence for medical debt (9-25-3, P.L. 2025 ch. 300/301).
- The homestead exemption does not apply to debts owed to federally insured deposit-taking institutions or to title 19 licensees (9-26-4.1(a)(7)). That may matter for bank-originated judgments.

## Vermont

**Sources read** (accessed 2026-12-05). Official Vermont Statutes Online, full-chapter pages https://legislature.vermont.gov/statutes/fullchapter/{T}/{CH}, which say they include the 2026 session:
- 12 V.S.A. ch. 023 (506, 552-558), ch. 111 (executions), ch. 113 (2901-2905), ch. 172 (4954)
- 9 V.S.A. ch. 004 (41a), ch. 051 (1924, 2051-2052)
- 27 V.S.A. ch. 003 (101-109), ch. 005 (section list)
- 27A V.S.A. ch. 003 (3-116); 32 V.S.A. ch. 133 (5254-5261); 4 V.S.A. ch. 029 (1109)

**Not found:**
- A tax-sale surplus provision. The whole of 32 V.S.A. ch. 133 was searched.
- An obsolete-mortgage statute.
- Religious-property or burial-lot exemptions.
- Judgment assignment. TBE is from case law via exemptions_proposed.yaml; no statute was read.

**Open questions for the buyer:**
- The lien runs 8 years from the final judgment. A renewed judgment relates back if the renewal complaint was recorded within the 8 years (2903(b)). That matches sol_proposed.yaml.
- Vermont has no tax-sale surplus statute in the text read. What is its post-Tyler status?
- Does 12 V.S.A. 556 (stay by injunction) reach a bankruptcy stay?
