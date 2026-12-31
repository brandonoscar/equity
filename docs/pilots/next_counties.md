# Next pilot counties: what each one is missing

Checked 2026-12-30. The table ranks counties in the owner's 14 buying states that already have a
court judgment source in the lake. They are ranked by how many judgments of $30,000 or more name
a company debtor, and each row says what keeps the county from being a pilot. The counties that
are already pilots are listed at the end for comparison: Westchester NY (#454), and Dauphin and
Butler PA (#456).

Every number was read from lake files on 2026-12-30, not taken from memory or from docs. About
0.5 GB was downloaded. No county site was searched, and nothing in the bucket was changed.

## How the numbers were made

**What was read.** For each court source, its `judgment`, `judgment_obligor` and `party` parquet
files. Rows with `superseded_at` set were dropped.

- **Exact counts.** Where every part was on disk, every part was read, so the counts are exact. That covers Hamilton IN, Northampton PA, Wayne PA, Westchester NY, Allen and Auglaize OH, Columbia GA, and the small TX and FL sources.
- **Sampled counts.** Everywhere else, every 10th or 20th part number was read; each source's `_sample.json` lists the parts. A part is usually a filing day. Hamilton IN's parts are months, and Montgomery PA's are weekly journal issues.

**Estimates from a sample.** A sample count is multiplied by the source's exact judgment total
(from its `_counts.json`) divided by the number of judgments in the sample. York PA and Denton TX
have no `_counts.json`, so their sample counts are multiplied by the sampling step instead.

**The n column** is the number of sampled company judgments behind an estimate. Below about 20,
the estimate is rough and the county could sit several places higher or lower. That applies to
ranks 13 to 20.

**Terms used in the table:**

- **Company debtor:** an obligor whose party row has `party_kind = org`. Obligors are `judgment_obligor` rows with role `principal`; creditors are not in that table.
- **All vs money only:** "Money only" leaves out judgments whose `judgment_type` is `other`. In the PA and OH sources those are mostly tax claims, municipal liens and federal tax liens. In Hamilton IN they are mortgage foreclosures.
- **Addresses stored:** the share of obligor rows whose party row has an `address_id`.

**Ranking.** Counties are ranked on "all". Ranked on "money only", Cumberland would drop from 2nd
to about 9th.

**Where the other columns come from:**

- **Recorder and parcels:** each source's `_counts.json` and its list of parts in the bucket.
- **Missing piece and platform:**
  - `docs/sources/vendor-platforms.md`, `recorder-sources.md` and `unclear-counties-2026-12-24.md`;
  - the coverage survey;
  - probes made on 2026-12-30, with at most eight plain requests per site, robots.txt first, and no searches.

## Ranked: the next 20

| # | County | Court source (parts read / stored) | Judgments | $30K+ with a company debtor: all / money only | n | Debtor addresses stored | Recorder index | Parcels | Missing piece | Free and allowed? |
|---:|---|---|---:|---:|---:|---|---|---|---|---|
| 1 | Hamilton IN | in.hamilton.judgment_dockets (25 / 25 monthly) | 55,203 | 3,764 / 3,665 (exact) | all | yes, 97.6% | none | state layers only (in.dlgf.parcels, in.statewide.parcels, sales disclosures) | recorder index | no: Fidlar Laredo is a subscription and Tapestry is $8.75 a search; the county site served an Anubis proof-of-work challenge (2026-12-30) |
| 2 | Cumberland PA | pa.cumberland.civil_judgments (126 / 2,529) | 70,647 | 3,733 / 677 | 171 | yes, 98.8% | none | pa.cumberland.parcels; last_sale | recorder index | no: Landex, paid; `www.landex.com/robots.txt` is `Disallow: /` for all agents |
| 3 | York PA | pa.york.civil_judgments (119 / 2,399) | about 103,000 | 1,920 / 1,700 | 96 | none: the court's answer carries them, the reader drops them | none | pa.york.parcels; last_sale | recorder index; debtor addresses | no: Landex (paid, robots.txt `Disallow: /`) and SearchIQS (Turnstile challenge; robots.txt bars ClaudeBot) |
| 4 | Montgomery PA | pa.montgomery.civil_judgments (53 / 516 weekly) | 34,350 | 1,877 / 852 | 185 | none (legal-journal source) | none | pa.montgomery.parcels; last_sale | recorder index; debtor addresses | no: rodviewer.montcopa.org (CountyFusion), robots.txt `Disallow: /` |
| 5 | Lancaster PA | pa.lancaster.civil_judgments (126 / 2,511) | 60,285 | 1,473 / 1,413 | 74 | none: carried by the court's answer, dropped by the reader | **partial**: pa.lancaster.recorder_index, 47 parts, no `_counts.json` | pa.lancaster.parcels; last_sale | finish the recorder index | yes: Tyler Self-Service guest search, reader built (`tyler_selfservice.py`). Finishing it is a full county load, which needs the owner's yes |
| 6 | Northampton PA | pa.northampton.civil_judgments (119 / 119) and suit_judgments (117 / 117) | 52,716 + 9,334 | 1,152 / 649 (exact; 748 + 404, the two sources share no judgments) | all | none: carried by the court's answer, dropped by the reader | none | pa.northampton.parcels; last_sale | recorder index | no: Landex |
| 7 | Lackawanna PA | pa.lackawanna.civil_judgments (121 / 2,406) | 25,538 | 1,073 / 784 | 52 | no: none of 29 debtors sampled had a street address (`infocon_prothonotary.py`) | **partial**: pa.lackawanna.recorder_index, 180 parts, no `_counts.json` | **none stored**: the county's own layer has 2018 owners (`blocked-alternatives.md`) | finish the recorder index; current parcels | recorder: yes, Tyler Self-Service, reader built; finishing it is a full load (owner's yes). Parcels: no current free layer found |
| 8 | Lycoming PA | pa.lycoming.civil_judgments (113 / 2,241) | 18,979 | 715 / 525 | 34 | none: carried, dropped by the reader | none | pa.lycoming.parcels | recorder index | no: SearchIQS (Turnstile; robots.txt bars ClaudeBot) |
| 9 | Washington PA | pa.washington.civil_judgments (53 / 524) | 43,386 | 684 / 523 | 68 | partly, 61.9% | none | pa.washington.parcels | recorder index | no: Landex |
| 10 | Washington OH | oh.washington.judgment_liens (99 / 1,964) | 25,264 | 459 / 162 | 17 | partly, 67.4% | none | oh.washington.parcels; last_sale | recorder index | no: CountyFusion, robots.txt `Disallow: /` |
| 11 | Lebanon PA | pa.lebanon.civil_judgments (117 / 2,237) | 16,216 | 403 / 233 | 19 | none: carried, dropped by the reader | none | pa.lebanon.parcels; last_sale | recorder index | no: Landex |
| 12 | Indiana PA | pa.indiana.civil_judgments (104 / 2,021) | 15,065 | 336 / 124 | 19 | none: carried, dropped by the reader | none | pa.indiana.parcels; last_sale | recorder index | no: GovOS PublicSearch, robots.txt bars Claude crawlers |
| 13 | Centre PA | pa.centre.civil_judgments (80 / 1,709) | 7,973 | 231 / 154 | 9 | none: carried, dropped by the reader | none | pa.centre.parcels; last_sale | recorder index | no: county WEBIA, paid ($10 activation and per-page credits) |
| 14 | Auglaize OH | oh.auglaize.judgment_liens (1,258 / 1,258) | 12,697 | 200 / 32 (exact) | all | yes, 94.9% | none | oh.auglaize.parcels; last_sale | recorder index | no: CountyFusion |
| 15 | Greene PA | pa.greene.civil_judgments (94 / 1,837) | 7,428 | 176 / 110 | 8 | none: carried, dropped by the reader | none | pa.greene.parcels | recorder index | no: SearchIQS |
| 16 | Wayne PA | pa.wayne.civil_judgments (1 / 1) | 7,706 | 162 / 95 (exact) | all | none (legal-journal source) | partial: pa.wayne.journal_deeds, 136 weekly parts (deeds and mortgages from the legal journal since March 2024, no satisfactions) | **none stored** (not checked here) | satisfactions and older deeds; parcels | journal: yes, built. Index: no, Landex |
| 17 | Bradford PA | pa.bradford.civil_judgments (179 / 1,852) | 6,765 | 105 / 31 | 10 | yes, 93.2% | none | pa.bradford.parcels; last_sale | recorder index | no: Landex |
| 18 | Clayton GA | ga.clayton.court_judgments (42 / 415) | 6,237 | 70 / 70 | 7 | none | none | ga.clayton.parcels; last_sale | recorder index | no: GSCCCA, paid, and its terms forbid robots |
| 19 | Montgomery TX | tx.montgomery.district_civil_judgments (114 / 2,329) | 14,360 | 64 / 64, a floor: 85% of sampled judgments have no amount | 3 | yes, 99.5% | none | tx.montgomery.parcels | recorder index | no: GovOS PublicSearch |
| 20 | Allen OH | oh.allen.judgment_liens (1,815 / 1,815) | 31,601 | 62 / 62 (exact), a floor: 79% of judgments have no amount | all | partly, 73.5% | none | oh.allen.parcels | recorder index | no: DTS PAXWorld needs a login |

Next after Allen is Sandusky OH: 58 / 58 (n = 3), with 100% of debtor addresses stored. Its
parcels come from the state layer only, and its recorder is on CountyFusion, which is not allowed.

### What the table shows

- **What is missing is almost always the recorder index** (deeds, mortgages, satisfactions). Every ranked county has parcels stored, except two:
  - Lackawanna: its own layer is stale.
  - Wayne PA: none stored.

  Hamilton IN has state layers only.
- **Only Lancaster and Lackawanna PA have a free, allowed full recorder index.**
  - Both are on Tyler Self-Service, the reader exists, and both are partly stored. Finishing either is a full county load, which needs the owner's yes.
  - Wayne PA's free legal-journal source is built. It has deeds and mortgages but no satisfactions.
  - Every other county's recorder is paid, needs a login, is behind a challenge, or has a robots.txt that bars us. The platforms are Landex, SearchIQS, CountyFusion, GovOS PublicSearch, Fidlar, GSCCCA, DTS PAXWorld and Centre's WEBIA.
- **Debtor addresses set the identity grade.**
  - Stored for nearly every debtor: Cumberland, Hamilton IN, Bradford, Auglaize and Montgomery TX.
  - None stored in the CountySuite counties: York, Lancaster, Lycoming, Indiana, Greene, Lebanon, Centre and Northampton. Their courts' answers do carry each party's whole contact record, address included, but the readers keep only the names, by design (`countysuite.py`, `countysuite_listing.py`; `vendor-platforms.md`, "only names are kept").
  - The effect on matching:
    - A person debtor there can match a parcel owner at grade C at most, unless the debt is recorded against the parcel.
    - A company debtor can still reach grade B on the same business name in the same county.
- **The blocked counties have two routes left: a records request for the index, or a paid account.** Both are the owner's call (`docs/sources/blocked-alternatives.md`, "Recorder records-request pilot").

## Terms and robots.txt for the top 10

Two independent readings were made of each county's recorder search:

- **First reading:** the repo's platform docs, plus probes on 2026-12-30.
- **Second reading:** made the same evening by a separate agent. It was told not to read the platform docs or the first probes. It found each county's search from the county's own site, then read robots.txt and the terms.

Neither reading logged in, solved a challenge, or ran a search. Where robots.txt barred a host, nothing more was fetched from it. The two readings agree on every county.

| # | County | Search host | Ruling (both readings) | robots.txt (verbatim) | Terms or page text (verbatim) |
|---:|---|---|---|---|---|
| 1 | Hamilton IN | Fidlar Laredo / Tapestry, linked from hamiltoncounty.in.gov | **no** | The county host's ClaudeBot group disallows only CMS paths (`Disallow: /admin`, `/Search`, ...), so that file does not bar the search. | The county's search page answered HTTP 200 with `<title>Just a moment&hellip;</title>`, an Anubis proof-of-work page; both readings stopped there. Laredo is a monthly subscription and Tapestry charges per search. Those fees come from search snippets and the coverage survey, not from fetched pages. |
| 2 | Cumberland PA | www.landex.com | **no** | `User-agent: *` `Disallow: /` | "The searching and review of records including all deeds back to 1750, is available online at www.landex.com 24 hours a day, 7 days a week." (cumberlandcountypa.gov/123/Recorder-of-Deeds) |
| 3 | York PA | www.landex.com; www.searchiqs.com (1749 to 1980) | **no** | landex.com: `User-agent: *` `Disallow: /`. searchiqs.com: `User-agent: ClaudeBot` `Disallow: /` (and the same for anthropic-ai and Claude-Web) | "Landex Remote - For FREQUENT users - title searchers Landex Webstore - For INFREQUENT users - public" (yorkcountypa.gov/1027/Additional-Resources) |
| 4 | Montgomery PA | rodviewer.montcopa.org | **no** | rodviewer.montcopa.org: `User-agent: *` `Disallow: /`. montgomerycountypa.gov: `User-agent: ClaudeBot` `Disallow: /` (and the same for anthropic-ai and Claude-Web) | not read, because both hosts bar us |
| 5 | Lancaster PA | lancastercountypa-web.tylerhost.net/web | **yes** | the tylerhost.net robots.txt answers 404 (no rules) | "By using this service, in any form, the user agrees to indemnify and hold harmless the County and anyone involved in storing, retrieving, or displaying this information for any damage of any type that may be caused by retrieving this information over the Internet." The page is the site's disclaimer (`/web/user/disclaimer`), and nothing in it limits automated use. No login, and no CAPTCHA markup on the search form. The county's older Infodex index on SearchIQS is **no** (robots.txt). |
| 6 | Northampton PA | www.landex.com (the county links no other search) | **no** | `User-agent: *` `Disallow: /` | "The Landex computer system to research records for the Recorder of Deeds office is available at both the Recorder of Deeds Division Office and the Archives Building." (norcopa.gov/available-records) |
| 7 | Lackawanna PA | lackawannacountypa-web.tylerhost.net/web | **yes** | 404 (no rules); the county site's robots.txt also answers 404 | the same Tyler disclaimer as Lancaster, word for word; no login, no CAPTCHA markup |
| 8 | Lycoming PA | searchiqs.com/palyc | **no** | `User-agent: ClaudeBot` `Disallow: /` (and the same for anthropic-ai and Claude-Web) | "...are also available online at searchiqs/com/palyc." (lycomingcountypa.gov, Recorder of Deeds page) |
| 9 | Washington PA | www.landex.com | **no** | `User-agent: *` `Disallow: /` | "ALL DEEDS STARTING AT THE YEAR 1781 TO THE PRESENT are available online and remotely from www.Landex.com" (washcopa.gov/recorder-of-deeds) |
| 10 | Washington OH | countyfusion10.govos.com, countyfusion9.kofiletech.us, washington.oh.publicsearch.us | **no** | Both CountyFusion hosts: `User-agent: *` `Disallow: /`. publicsearch.us: `User-agent: ClaudeBot` `Disallow: /` (and the same for anthropic-ai and Claude-Web) | "To do a records search at the Recorder's Office, visit our online records search website or Cloud-based record search" (washingtongov.org/324/Recorder) |

The second reading also checked Lebanon PA: no, because Landex's robots.txt bars all agents and the county calls the service a subscription.

Before any Lancaster or Lackawanna build, recheck that the results step serves no CAPTCHA. Pecos and Upshur TX later added one on their Tyler disclaimer pages.

## Readers to build: none clearly allowed

The plan named four recorder readers to build first: Hamilton IN, Cumberland, York and Montgomery
PA. All four are blocked or paid (table above). The probes sent 4 to 8 requests per site, 3 s
apart, and ran no searches.

Nothing else in the ranking is a clearly allowed missing piece without a reader:

- **Lancaster and Lackawanna PA:** the reader exists. Finishing them waits on the owner's yes to a full load.
- **Lackawanna parcels:** the only layer found has 2018 owners.
- **Wayne PA parcels:** not checked.
- **Tarrant TX:** the county-run CountyFusion site has no access block (robots.txt 404, guest session, no CAPTCHA). But it cuts every results page off before the first row (`vendor-platforms.md`). That makes it a technical recheck, not a clearly allowed route. Tarrant's stored judgments carry no amounts in any case.

No reader was built.

**Line for the owner (not my file):** in the eight CountySuite counties, keeping the debtor address
the courts already send would lift person matches above grade C. That means a change to
`countysuite.py` and `countysuite_listing.py`, and re-reading those counties, which needs the
owner's yes.

## Can't tell: amounts not stored

These sources hold judgments, but most stored rows carry no principal. So a $30K count can't be
made; it is unknown, not zero.

| County | Source | Judgments | Rows with no principal (as read) | Debtor addresses stored |
|---|---|---:|---:|---|
| Warren OH | oh.warren.judgment_liens | 55,667 | 2,707 of 2,707 | none |
| Wayne OH | oh.wayne.judgment_liens | 32,978 | 1,576 of 1,576 | 99.9% |
| Harris TX | tx.harris.district.civil_judgments | 25,647 | all; no obligor files stored (party files are) | — |
| Citrus FL | fl.citrus.civil | 25,571 | 25,552 of 25,571; no obligor files stored (party files are) | — |
| Hancock OH | oh.hancock.judgment_liens | 19,960 | 2,237 of 2,275 | 91.9% |
| Denton TX | tx.denton.county_civil_judgments | about 15,100 | 757 of 757 | 0.1% |
| Columbiana OH | oh.columbiana.judgment_liens | 9,941 | 488 of 488 | 98.8% |
| Meigs OH | oh.meigs.judgment_liens | 6,000 | 440 of 587 (10 estimated $30K+ company judgments; n = 1) | 86.8% |
| Wise TX | tx.wise.civil_judgments | 4,681 | 239 of 239 | none |
| Richmond GA | ga.richmond.civil_judgments | 3,947 | 231 of 231 | none |
| Dallas TX | tx.dallas.county_civil_judgments | 3,899 | all | none |
| Columbia GA | ga.columbia.court_judgments | 2,739 | all | none |
| Tarrant TX | tx.tarrant.county_civil_judgments | 483 | all | none |
| Angelina, Calhoun TX | district civil judgments | 70, 66 | all | none |
| Hillsborough FL | fl.hillsborough.civil.cases | 35 | all | none |

**Crawford OH** (oh.crawford.judgment_liens, 14,166 judgments) is different: most of its amounts
are present (227 of 771 sampled have none). It has about 147 judgments of $30K or more, but none
of those sampled names a company debtor.

**Hernando FL** (fl.hernando.civil) has no judgment files stored.

**Left out:** courts with low dollar limits (small-claims, municipal or justice courts), or with
almost no judgments of $30K or more. These are:

- Travis TX JP (98,288 judgments)
- Butler OH county courts, areas 1 to 3 (about 15,000)
- the Ohio municipal courts: Wayne, Auglaize, Columbiana, Cambridge, Gallipolis and others
- the Georgia magistrate courts and Dougherty GA
- the Warren, Sandusky and Noble OH county courts

## Already pilots (for comparison)

| County | Court source | $30K+ with a company debtor | Debtor addresses stored | Recorder index | Parcels |
|---|---|---:|---|---|---|
| Westchester NY | ny.westchester.civil_judgments (2,415 / 2,415) | 5,398 (exact; 101,244 judgments) | yes, 100% | ny.westchester.clerk_index, 3,644 parts, finished | state layer ny.statewide.parcels |
| Dauphin PA | pa.dauphin.civil_judgments (127 / 2,515) | 1,874 | none: carried, dropped by the reader | pa.dauphin.recorder_index, 3,654 parts, finished | pa.dauphin.parcels |
| Butler PA | pa.butler.civil_judgments (242 / 2,372) | 736 | none: carried, dropped by the reader | pa.butler.recorder_index, 3,651 parts, finished | pa.butler.parcels; last_sale |

Five Westchester judgments are dated after 2026, the latest 3036-01-21. These are date errors in
the source, so its stored last day is wrong.
