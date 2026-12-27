# Fifteen pieces of work, one per session

Researched 2026-12-27. Planning only: nothing was merged, loaded or deleted.

**How to read the claims.** *Checked* means it was seen in the code, stored data or GitHub on 2026-12-27.
*Sampled* means it was measured on a sample. *Estimate* means it was worked out, not measured. Hours are estimates.

## The short version

1. **The weekly match ignores most of the recorded judgments we collected.** We store about 290 recorder
   indexes, and its source list names only a handful. Duval County FL alone holds 1,853,256 recorded
   judgment filings that it never reads (checked). This is the most valuable fix, and it needs no new data.
2. **Search can answer without the 34 GB download.** One name was found straight from storage in 0.5 to
   1.2 seconds, reading 3 to 15 MB (sampled on the real 272.7M-name index).
3. **The connection search can give wrong answers.** In a test, a debtor whose company shares a registered
   agent with 300 others got back 200 unrelated companies and lost the debtor.
4. **One rule marks the wrong mortgage as paid off about half the time.** On New York records where the right
   answer is known, it was right on 501 of 1,074 (sampled). Equity looks bigger than it is.
5. **90% is reachable for seven of the eight kinds of test.** Title reports stop near 89%, because some
   Philadelphia payoffs cannot be tied to one mortgage.

### Your blind spots, most important first

| # | Gap | Evidence | If ignored |
|---|---|---|---|
| 1 | No second copy of the data, no undo, no lock | Uploads overwrite and deletes are permanent. No backup or restore code was found | One bad load or delete is final |
| 2 | Alarms nobody reads | 115 issues open, none ever closed. 4 of the last 11 refreshes failed | Data goes stale quietly |
| 3 | The loader hides failures | In one run, 26 builds failed while all 21 jobs said "success". Connecticut liens: 834 stored, 853,668 rows published | We think we have data we don't |
| 4 | State rules are not approved | 0 of 1,330 draft rules approved; time limits exist for about 12 states | Can't say if a judgment is still collectable |
| 5 | Answers don't show how old their data is | The date is stored but not shown | Trey bids on a judgment already paid |
| 6 | Trey's own records live on temporary machines | The contact log and deal ledger are local files only | His notes and results can vanish |
| 7 | No payoff figure | Nothing works out interest to a date | Trey does it by hand |
| 8 | The main branch is unprotected | Checked on GitHub | Any session can push past the checks |
| 9 | Legal questions sit unanswered | `reports/Legal reads needed.md` has no answers recorded | See "Decisions" |

Already covered, so not planned: where each fact came from, blocking bad refreshes (PR 314), privacy filters,
aliases, reports as of a past date, and search speed on a local copy (PR 320).

## The 15 pieces

Ranked by value. "New" means a fresh session.

| # | Piece | Who | Can start | Hours |
|---|---|---|---|---:|
| 1 | Put recorded judgments into the weekly match | Weekly debtor-property match | after PR 318 and 317 | 5 |
| 2 | Fix the connection search and finish fast search | Search indexing optimization | now | 5 |
| 3 | One big table of every mention, read from storage | New | now | 5 |
| 4 | Unblock the loader and add cheap lists | US real estate data coverage | after PR 317 | 5 |
| 5 | Backup, undo and locks | New | after PR 318 | 5 |
| 6 | "Everyone tied to this debt" | New | now | 5 |
| 7 | Tie payoffs to mortgages without a reference number | New | after PR 318 | 5 |
| 8 | Accuracy tests that can't slip | The session that built the audit | now | 5 |
| 9 | Paid, vacated, expired and dismissed statuses | Fix test_resolve leaking state | after its payoff links | 4-5 |
| 10 | Tie mortgages to parcels | New | now | 5 |
| 11 | Use the 138 unread owner lists | Equity repo merge session 2 | after piece 1's first step | 5 |
| 12 | Alarms someone reads | Schema drift and data damage | after PR 314 | 4-5 |
| 13 | State rules, payoff and renewal calendar | New | now | 5 |
| 14 | Lawyer packet that shows data dates | New | now | 5 |
| 15 | Searches for unusual links | New | now, on test data | 4-5 |

**First five:** 1 to 5. Six pieces that need no merge can all start today: 3, 6, 8, 10, 13 and 14.
Pieces 2 and 15 can also start now.

**What unlocks the rest:** merging PRs 318, 317, 314 and 320. Four sessions are waiting on that.

**Total:** about 73 hours of session work (estimate). Some of it is waiting on tests: one CI run takes about 83 minutes.

### Who owns which files

No two pieces edit the same file.

| # | Owns |
|---|---|
| 1 | `matching/resolve.py`, new `config/match_sources/`, `config/debt_kinds.yaml` |
| 2 | `search.py`, `search_index.py`, `search_timing.py`, `docs/search.md` |
| 3 | new `mentions.py`, `remote_lookup.py`, `docs/mentions.md` |
| 4 | `lake.py`, `lake.yml`, `hosted_recorders.yaml`, `irs_990.py`, `richmond_civil.py`, `ct.sots.liens.yaml`, new `lien_no_parcel.py`, new Colorado config |
| 5 | `lake_sync.py`, `match.yml`, `matching/decisions.py`, new `backup.py`, `backup.yml` |
| 6 | new `connections.py`, `config/link_rules.yaml`, `mcp_server.py` |
| 7 | new `matching/release_links.py`, `matching/equity.py`, `forensic.py` |
| 8 | `audit.py`, `audit_software.py`, new `tests/accuracy/`, `accuracy_floors.yaml`, `accuracy.yml` |
| 9 | `adapters/liens.py`, the ACRIS, NY tax warrant and Philadelphia deed configs, `bankruptcy_facts.py`, `matching/bankruptcy.py` |
| 10 | `deed_links.py`, `deed_links.yaml`, new `mortgage_links.py` |
| 11 | parcel, roll and sale configs of the unread lists, new files in `config/match_sources/owners/` |
| 12 | `nightly.yml`, `refresh.yml`, `refresh.py`, `adapters/health.py`, `health_history.py`, `docs/ops/` |
| 13 | `sol.yaml`, `state_rules_proposed.yaml`, `state_rules_page.py`, `collect.py`, `matching/gate.py`, new `payoff.py` |
| 14 | `claim_package.py`, `title_report.py`, `lead_export.py`, `ledger.py`, `deal_ledger.py`, new `freshness.py` |
| 15 | new `correlations.py`, new files in `config/searches/` |

`adapters/registry.py` and the generated coverage pages are shared: add your own lines only, and regenerate the pages last.

### Rules for every session

- Pull the latest `main`, then check open pull requests and branches for the same files or source names.
- If a pull request you depend on is not merged, build on top of its branch and say so.
- Open a pull request. Do not merge it.
- Do not delete or reload stored data, publish the shared index, or start a full 78-state match without Brandon's yes.
- Do not pull the shared search index (34 GB, about $3 each). Only pieces 2 and 15 may, once each.
- No AI in the product. No real person's name or address in the repository, a pull request or a log: it is public.
- Public and free sources only. Respect robots.txt and site terms. No CAPTCHA or login workarounds. Contact nobody.
- Changes under `ci/`, `.github/`, `tests/golden/`, `Makefile`, `pyproject.toml`, `config/sol.yaml`, `config/rules.yaml` or
  `config/doc_types.yaml` need Brandon's review.
- Do not message other sessions. Finish with what was measured, what was not, and what needs a decision.

---

## 1. Put recorded judgments into the weekly match

**Why.** The match reads three Florida counties' records and skips Duval (1,853,256 judgment filings), Santa Rosa (119,812),
Brevard (74,705) and Volusia (65,901). Erie NY (88,943) is skipped too. From a sample, about 9,000 Duval filings
since 2016 name a company that also owns Duval land (estimate). These records print no debtor address,
so companies reach grade B at best, and people stay grade C unless you decide otherwise.

**Who.** Weekly debtor-property match: it wrote PR 318. **Depends on** PRs 318 and 317.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 1: put recorded judgments into the weekly match.

1. First hour, as its own small pull request: let resolve.py read extra debtor and owner sources from config/match_sources/debtors/ and config/match_sources/owners/, one file per state, added to the STATES table. Piece 11 waits for this.
2. Add the recorder judgment, tax lien and lis pendens documents of Duval, Santa Rosa, Brevard, Volusia, Indian River and Osceola FL and Erie NY. Use debtor_doc_types so deeds and mortgages are never read as debts. Confirm which party side is the debtor from each county's fixtures.
3. Then add lists stored but never matched: EPA administrative orders, mine safety penalties, California labor judgments and Utah court judgments. Find their exact ids and branches first.
4. Measure matches before and after, by rule. Same name and same county makes a company grade B and a person grade C. Do not change that.
5. Hand-check 50 new company matches and report how many are right.

You own src/equity/matching/resolve.py, config/match_sources/ and config/debt_kinds.yaml. Do not edit equity.py, graph.py, search files or owner configs.
Done when: Florida runs inside the time and disk limits, no existing match is lost without a reason, and the 50 checks are reported.
If you finish early: do Orange CA and the Texas recorder counties, then measure how often a full three-word person name plus county is right on five counties.
```

## 2. Fix the connection search and finish fast search

**Why.** `--network` treats creditors and lenders as shared hubs, but not registered agents (`search.py:72`). It then sorts by id and
cuts at 200, so companies push out people. PR 320 makes it faster but doesn't fix this. The identity test
also fails on 8 of 96 cases because one check skips the property's ZIP; adding it takes that kind from 82% to 91%.

**Who.** Search indexing optimization: it wrote PR 320.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 2: fix the connection search and finish PR 320.

1. Build a synthetic test first: a debtor in one LLC whose registered agent serves 300 LLCs. Today network() returns 200 companies and drops the debtor.
2. Fix it: registered agents are hubs; an address or business tied to more than 50 records is shown but not followed; keep the nearest results first; return "truncated" and "hubs" so a cut is never silent. Read judgment_obligors too.
3. In grade_pair, also compare the debtor's ZIP with the property's ZIP, as the leads SQL already does, and treat the same street written two ways as one address. Prove grade_pair and the leads table agree on a sample.
4. A violation's lot must not make its respondent the owner at grade A when the names differ. Read the four audit cases before changing it.
5. Add title_vesting, judgment_detail, claim_holder and party_identifier to the index.
6. Add the missing judgment sources to a local index and time it. Do not publish.

You own search.py, search_index.py, search_timing.py and docs/search.md, plus the files already in PR 320. bankruptcy_facts.py belongs to piece 9 and forensic.py to piece 7. PR 317 also edits both search files: build on it if it has merged.
Done when: the 300-LLC test keeps the debtor, and every other lookup gives the same answer as before.
If you finish early: write the plan and exact cost for a full index build, for Brandon to approve.
```

## 3. One big table of every mention, read from storage

**Why.** This is the "search across many columns" you described. One row for each time a name, address, parcel, document or case
appears anywhere, with its role and source. On 10.6M real rows, finding any value took 0.017 s and two steps of connections 0.023 s
(sampled). For everything we store: about 850M rows and 92 GB in three sort orders (estimate).

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "How search works here" apply. You are piece 3: build the mentions table and a reader that needs no big download.

1. In the first hour, write docs/mentions.md with the exact columns: value, kind (name, address, parcel, document, case, business), role, record, source, date. Piece 6 builds on it, so push it first.
2. Build src/equity/mentions.py: three copies sorted by name, by address and by record, split into 256 groups by hash, in blocks of about 20,000 rows, with a small map file of each block's lowest and highest value. Count how many records share each value, so hubs are known.
3. Build src/equity/remote_lookup.py: read only the blocks needed, straight from storage, using the map. Check whether Cloudflare R2 through r2_store.py supports reading part of a file.
4. Build Ohio locally from stored files. Keep downloads under 5 GB and use at most 8 connections.
5. Compare 200 lookups with the source files. Report seconds, megabytes and rows for each kind of lookup.

Leave out sources marked restricted. You own only the new files. Do not edit search.py or search_index.py. Upload nothing to shared storage without Brandon's yes.
Targets: any value under 2 seconds and 20 MB from storage; under 0.2 seconds locally.
If you finish early: add a second state, then update one source without rebuilding the rest.
```

## 4. Unblock the loader and add cheap lists

**Why.** One bad file stops a whole source. Connecticut liens stop on a release that names no parcel. Nonprofit officers stop on one zip file
Python can't open (1 of 59 parts stored). Richmond GA judgments stop on one busy day, with 2,809 days waiting. Each may take
an hour to fix, and Connecticut alone should add about 760,000 liens and loan filings, nearly all with a debtor address.

**Who.** US real estate data coverage: it owns PR 317. **Depends on** PR 317.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 4: unblock the hosted loader and add cheap lists.

Facts: in GitHub run 52108960986, 26 builds ended rc=1 while all 21 jobs showed success. The reason is never printed.
1. Print the end of a failed build's log and mark that job failed. Make sure the log cannot print people's names.
2. Let a build record a bad part and go on to the next. A source with skipped parts must never be marked finished.
3. Stop retrying sources that answer 403 (Utah County UT) or that need a file downloaded by hand (Texas and California unclaimed property).
4. Fix ct.sots.liens (a partial release with no parcel breaks a V0004 check; put any new code in its own module, because piece 9 owns adapters/liens.py), us.irs.990_officers (the 2020 CT1 zip) and ga.richmond.civil_judgments (2018-04-18 has more than one page).
5. Add Colorado trade names (data.colorado.gov u7sb-g482). Check its licence yourself first.
6. Move slow county loads that chat sessions now run to the hosted loader, except Tyler sites. Check that GitHub can reach each one, and that no session is still running it.

I approve running the loads for the sources in steps 4 and 5. You own lake.py, lake.yml, hosted_recorders.yaml and those sources' files. Do not edit resolve.py, lake_sync.py or search files.
Done when: a planted bad part does not block the rest, a planted failure turns the job red, and stored counts match the state's own totals.
If you finish early: work through the other rc=1 sources.
```

## 5. Backup, undo and locks

**Why.** The data lives in one storage bucket. Uploads replace files and deletes can't be undone. Two sessions loading the same source
overwrite each other silently, which has happened. Size is about 330 GB; a second copy on Cloudflare R2 is about $5 to $6 a month,
plus up to about $30 once to copy it (estimates).

**Depends on** PR 318, which edits `lake_sync.py`.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 5: make lost data recoverable.

1. Measure the exact size and file count of the bucket, then price a second copy with current public prices.
2. Build src/equity/backup.py: copy only new or changed files to a second store, keep replaced versions for 30 days, and check each copy by checksum.
3. Build a restore command for one source, for one date. Test it on a made-up source: delete, restore, compare byte for byte.
4. Add a lock per source, so a second load of the same source is refused and told who holds it. Locks expire. Test two writers at once.
5. Save the contact log, deal ledger, watchlist and suppression list to a private place in the bucket, never in the repo. First confirm from the code and docs that the bucket is private. Ask me before the first upload.
6. The weekly match restarts match_decision_log each run, because it never downloads the old one. Confirm this, then fix it so a person's decision survives.

You own lake_sync.py, match.yml, matching/decisions.py, and new backup.py and backup.yml. Do not copy, delete or change real stored data until I approve the cost and the account.
If you finish early: a monthly automatic restore test.
```

## 6. "Everyone tied to this debt"

**Why.** Trey's example: another name on an unrelated document turned out to matter. Today no search answers "who else could be liable?" with
proof and a strength for each link. A shared name is never proof that someone owes.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "How search works here" apply. You are piece 6: build two searches.

A. tied-to-debt: everyone connected to one judgment or lien. Co-debtors, co-borrowers, co-owners, trustees, the debtor's companies and their officers, successor companies, people at the same address, and anyone who got land from the debtor from 180 days before to 365 days after the debt.
B. two-steps: everything connected to a name, address, parcel, case or document within two steps.

Every link shows its document reference, dates and one of five fixed strengths: 1 owes (named on the same debt); 2 same record (tied, not shown to owe); 3 same identity (matcher grade A); 4 review (grade B); 5 lead (shared address or name only, never followed further). A path is as strong as its weakest link. Never say someone is liable, and never make up a score.
Registered agents, lenders, attorneys and anything tied to more than 50 records are shown but not followed, and always listed.

Build src/equity/connections.py, with the rules in config/link_rules.yaml, a command line and the MCP tools. Start on synthetic data and the columns piece 3 publishes in docs/mentions.md. Also support the current index. Reuse the logic in matching/graph.py; do not edit it.
You own connections.py, link_rules.yaml, mcp_server.py and their tests. Do not edit search.py or forensic.py.
Done when: every link can be found again from its reference, namesakes never rise above "lead", and the 300-LLC agent test passes.
If you finish early: a one-page printout per debt.
```

## 7. Tie payoffs to mortgages without a reference number

**Why.** Many counties' payoffs don't say which mortgage they pay. Today's rule in `matching/equity.py` picks the newest loan by the same
borrower, which after a refinance is often the live one. A stricter rule was right on 178 of 181 mortgages it called paid (98%), but found only half
of the paid ones. In Philadelphia it settled 65% of payoffs (all sampled).

**Depends on** PR 318, which edits `matching/equity.py`.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 7: tie payoffs to mortgages when the record gives no reference number.

Facts: party_release in matching/equity.py takes the newest earlier mortgage with the same borrower. On New York records with known answers it was right on 501 of 1,074.
1. Rebuild that test: New York payoffs that cite their mortgage, with the citation hidden. Use the repo's own name key. Record today's score.
2. Build matching/release_links.py. A pair needs the same parcel, a mortgage recorded on or before the payoff, a shared borrower, and a releasing party that is the lender, a recorded assignee, or MERS on both. One payoff closes one mortgage.
3. Call a mortgage paid only when every possible pairing needs it. Otherwise say "one of N is paid, which one is unknown". Never break a tie by date.
4. Use the same code in the weekly match (equity.py) and the lien list (forensic.priority_stack), so they agree. Store the basis and the number of candidates.
5. Report how many mortgages change status in Philadelphia, and hand-check 40.

You own those three files and their tests. Do not edit search_index.py, resolve.py, configs or the New York citation links, which another session is building.
Done when: at least 97% of mortgages called paid are right on the New York test, and no tie is guessed.
If you finish early: run it on other counties whose payoffs cite nothing.
```

## 8. Accuracy tests that can't slip

**Why.** The audit has 600 cases, but only for New York City and Philadelphia, and nothing runs it automatically. Two of its own rules need fixing:
a dismissed bankruptcy always counts as wrong, whatever the software says, and one Philadelphia payoff can close every loan from that lender.

**Who.** The session that built the audit (branch `claude/amazing-cerf-rgtquz`): the private case files may exist only on its machine.
**Have it save them first.**

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "Getting to 90%" apply. You are piece 8: turn the accuracy audit into tests that can't slip. Start from branch claude/amazing-cerf-rgtquz.

1. First, make sure the 600 private case files are safe. Tell me where they are and ask before uploading them to private storage.
2. Fix the audit: list every miss in a case, not only the first; let a bankruptcy pass when the software states the outcome; make a Philadelphia payoff close one mortgage. Add "cannot be known from the public index", and always print its share next to the score.
3. Fast set, on every pull request: about 60 made-up cases, at least one per known cause, inside the normal tests.
4. Full set, nightly: only the stored rows the cases need, kept private, run from main only. Print counts per kind and cause. Never a name, address or case id, and no error text that could hold one.
5. A floor per kind in config/accuracy_floors.yaml that can rise but not fall. Hold out 30% of cases by hash and report only their score.
6. Add Trumbull County OH: 50 cases, with answers taken from the auditor's transfer file and tax roll, not from our index.

You own audit.py, audit_software.py, tests/accuracy/, accuracy_floors.yaml and accuracy.yml. Do not change matcher or search rules: list what to fix.
Done when: a rule broken on purpose fails the check, and a planted name never reaches a log.
If you finish early: Sussex County DE, then a third place. Until then, a 90% score speaks only for the places tested.
```

## 9. Paid, vacated, expired and dismissed statuses

**Why.** These account for about 73 of the 279 misses. New York prints the date a tax warrant was vacated or expired, and we don't use it.
Sold tax liens load as "other", so they never appear in the lien list (39 misses). Philadelphia Land Bank deeds do the same (6).
Our bankruptcy data shows a dismissed case only as closed (17).

**Who.** Fix test_resolve leaking state into derived_facts, after its payoff links: both touch the New York records.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 9: make every debt show the status its source prints. Finish your New York payoff links first.

1. New York State tax warrants: store the closing reason and date the State gives (vacated, expired, satisfied). Do not turn them all into "released".
2. New York City: load the sold tax lien certificate (TLS) as a tax lien with its holder, closed by its discharge. Do not decide its rank against mortgages: show it as "rank not decided" until Trey answers.
3. Philadelphia: map DEED LAND BANK, and list every other code that lands in OTHER, with counts.
4. City judgments (OATH): find why 8 were never loaded and how old the stored copy is. Propose a refresh schedule.
5. Go through every debt source. List each one that prints a status or closing date we ignore, then fix the ten largest.
6. Bankruptcy: use the dismissals and discharges already in the court feeds, and fix bankruptcy_facts, which runs out of disk (PR 320 describes it).
7. Say which sources must be reloaded for the fixes to show, and ask before reloading.

You own adapters/liens.py, ny.nyc.acris.yaml, ny.dtf.tax_warrants.yaml, pa.philadelphia.rtt.yaml, bankruptcy_facts.py, matching/bankruptcy.py, and the configs you fix in step 5 (skip ct.sots.liens). Do not edit search.py, forensic.py or resolve.py.
If you finish early: build the reader for the Federal Judicial Center bankruptcy file on made-up rows. A person must download the real file, because the site bars scripts.
```

## 10. Tie mortgages to parcels

**Why.** A mortgage that isn't tied to a parcel can't reduce that parcel's equity. In a Duval sample, 2,135 of 5,806 mortgages (37%) match exactly one deed
by the same day and same name. Only 39,071 Duval deeds are tied to a parcel so far, so fixing deeds comes first.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 10: tie recorded mortgages to parcels using data we already store.

1. Count, for the 20 largest recorder sources, how many deeds, mortgages and payoffs have a parcel.
2. Check whether Florida's stored sale file carries book and page numbers for older years. If so, extend deed_links.
3. Build mortgage_links.py: a mortgage takes its deed's parcel only when it was recorded the same day, the borrower is the deed's buyer by exact name key, and exactly one deed fits.
4. Carry the parcel to assignments and payoffs that cite the mortgage.
5. Prove it: compare agreement on true pairs with random pairs, as config/deed_links.yaml does, and hand-check 50.
6. Label every link "linked by rule", with the rule and both document references. Never present it as printed on the record.

You own deed_links.py, deed_links.yaml, mortgage_links.py and their tests. Do not edit resolve.py, search_index.py or adapters: write down the exact hook each needs. Duval prints no loan amounts, so say "a mortgage exists, amount unknown".
Done when: no link exists where two deeds fit, and the share with a parcel is reported before and after for each county.
If you finish early: West Virginia counties, Chester PA and DeSoto MS.
```

## 11. Use the 138 unread owner lists

**Why.** 138 stored parcel lists with 6.45M owner rows are in no match run. The largest are Bexar TX (723,652), El Paso CO (416,142) and
Rutherford TN (181,206). King County WA sales (2.45M, with names) are stored but not registered.

**Who.** Equity repo merge session 2. **Depends on** piece 1's first step.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 11: make every stored owner list part of the match.

1. List every stored source with owner rows that no match run reads, largest first, with the branch that holds its config.
2. Register the missing configs. Skip any source held for its site's terms, and any marked as a duplicate.
3. Add them through files in config/match_sources/owners/, which piece 1 creates. Until that exists, do steps 1 and 2 only.
4. Where a county and a statewide list overlap, prefer the one with owner mailing addresses, and tell me each choice.
5. Add King County WA sales and Cook County IL mortgages 2011-2015. Cook has no payoffs here, so mark those "open or paid unknown".
6. Run three states before and after, and report new matches by rule.

You own the parcel, roll and sale configs of those sources and the new owners files. Do not edit resolve.py, debtor lists or loaders.
Done when: unread owner rows fall from 6.45M to under 1M, and the coverage pages are regenerated.
If you finish early: list the stored sources whose code is on no branch at all.
```

## 12. Alarms someone reads

**Why.** 115 alert issues are open and none was ever closed. The nightly check was cut off on 25 and 27 December. The refresh keeps failing
at one step, where the sale-listing code asks for a column that some files don't have (`superseded_at`).

**Who.** Schema drift and data damage: it wrote PR 314. **Depends on** PR 314.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 12: make failures impossible to miss and quick to read.

1. Fix the refresh crash in listings() in refresh.py (missing column "superseded_at"). Replay the recent failed runs to prove it.
2. Split the nightly source check so it finishes in under 2 hours.
3. Keep one alert issue that updates itself: the worst problems first, grouped by cause, and closed when clear. Do not close the 115 old issues: give me the list first.
4. Alert when a scheduled job is cancelled, late, or finishes without doing anything.
5. Add the watchlist (equity.watch) to a schedule only if its results can stay private. The repo and its logs are public.
6. Write docs/ops/runbook.md: what runs when, how to tell it worked, and what to do when it didn't, for someone who has never seen the project.

You own nightly.yml, refresh.yml, refresh.py, adapters/health.py, health_history.py and docs/ops/. Do not edit lake.py, lake.yml, match.yml or lake_sync.py.
Done when: a cancelled job and a failed source each raise one clear alert.
If you finish early: sort the 278 failing source checks by cause, then propose how to split the 83-minute CI run.
```

## 13. State rules, payoff and renewal calendar

**Why.** This moves more of Trey's open requests than any other piece: about 80 of 302 (estimate). 1,330 draft rules exist and none is approved. Ohio judgments
older than five years are called expired, but the draft says they are dormant and can be revived. Nothing works out what is owed today.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 13: make state rules easy to approve, then use them.

1. Build a one-page sheet per state for Trey: each rule in one plain sentence, the statute link, and yes / no / fix. Do OH, FL, PA, NY, TX, GA, IL and NJ first, then the other buying states. Read each statute again at its official site and mark any that disagrees with the draft.
2. Support rules that depend on the judgment's date or type, following docs/sol_schema_proposal.md.
3. Separate "dormant, can be revived" from "expired".
4. Build payoff.py: simple interest from the judgment date to a chosen date, less payments, shown line by line. Refuse when the rate is not approved or not printed.
5. Build a renewal calendar: days left to renew, for every judgment whose rule is approved.
6. Reuse the garnishment and charging-order drafts on branch search/state-rules-garnishment.

Store dates and the statute, never a legal conclusion. Approve nothing yourself: values stay "proposed" until Trey or Brandon signs off.
You own sol.yaml, state_rules_proposed.yaml, state_rules_page.py, collect.py, matching/gate.py and payoff.py. Do not edit claim_package.py or search files.
Done when: worked examples pass for each of the eight states, and an unapproved state answers "unknown".
If you finish early: the same sheet for the remaining states.
```

## 14. Lawyer packet that shows data dates

**Why.** The claim package and title report cite every fact, but they don't say when each source was last read, what is owed today, or whether the chain of
assignments is complete. Trey's results sit in two overlapping ledgers that nothing learns from.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 14: a packet Trey can hand to a lawyer.

1. Build freshness.py: the date each source was last read, taken from stored state files. Show it beside every fact in the claim package, title report and lead export, with a warning when a debt source is over 30 days old.
2. Add the full chain of assignments, with gaps named. Say "service of process: not checked" when we have no record.
3. Add the payoff from piece 13's payoff.py. Until it exists, show "not calculated".
4. Print the statute behind each rule used, and whether it is approved.
5. Make one clean printable page per claim, plus a list of the documents to order.
6. Merge ledger.py and deal_ledger.py into one, keeping every old entry and the same totals. Add recovered amounts by grade and type of creditor, as counts and totals only.

You own claim_package.py, title_report.py, lead_export.py, ledger.py, deal_ledger.py and freshness.py. Do not edit search files, collect.py or forensic.py. Use synthetic data in tests; real packets stay in data/derived.
Done when: every line has a reference and a date, and old ledger totals match.
If you finish early: a sample packet with made-up names for Trey's lawyer to mark up.
```

## 15. Searches for unusual links

**Why.** These are the connections nobody would think to look for. The data for all of them is already stored.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "How search works here" apply. You are piece 15: build saved searches for unusual links.

Build each as a saved search with a count, the documents that prove it, and a warning when it rests on a name alone:
1. Debtor companies that share one mailing address.
2. A co-borrower on an old loan who is not on the judgment.
3. The buyer of a debtor's land shares an address with the debtor's company.
4. The same officer behind a dissolved company and a new one at one address.
5. Two debtors who keep appearing on the same documents.
6. A debtor on a building permit for land titled to someone else.
7. A debtor whose company files a federal benefit plan (a company lead, not proof of a job).
8. A surety on a debtor's licence bond.
9. Business assets pledged by several debtors on one loan filing.
10. A garnishee in one case who appears in other debtors' cases.
11. A debtor named as a creditor in someone else's bankruptcy.

Check config/searches/ first and do not rebuild what exists. Write and test on synthetic data, then pull the shared index once and check 20 real results per search. Drop any search that is mostly noise, and say so. Results go to data/derived, never the repo.
You own correlations.py and new files in config/searches/. Do not edit existing searches, search.py or forensic.py.
Done when: each search has a count, a timing and a hand-checked hit rate.
If you finish early: count how often names or captions print "guarantor", "spouse of" or "successor to". Our data marks every judgment debtor "principal" today, so a real count tells us if those roles can be filled.
```

---

## Next in line

- **More test places:** Sussex DE and Utah County UT, after piece 8. Without them, 90% speaks only for the places tested.
- **A simple screen for Trey:** search, saved lists, one page per lead, named logins. Wait for piece 1's matches, a hosting price and the lawyer's answer below.
- **Dismissed bankruptcies:** the free court file has every case since 2007 but bars scripts, so it needs your download.

## Getting to 90%

Scores are from the audit of 2026-12-25. The projections are best cases: a fixed case can hide a second problem.

| Kind | Now | Best case after the fixes | Which pieces |
|---|---:|---:|---|
| Clean people | 100% | 100% | none |
| People and companies | 82% | 93% | 2 |
| Money judgments | 72% | 96% | 9, plus fresh city data |
| Bankruptcies | 66% | 92% or more | 8 and 9, plus the court file |
| Mortgages | 34% | 93% | New York links (running) and 7 |
| Tax sales | 30% | about 90% | 9 and 7 |
| Lien order | 12% | 92% | New York links, 9, and Trey's ruling on tax lien rank |
| Title reports | 25% | about 89% | New York links, 9 and 7 |

**Why title stops short:** about 11 of the Philadelphia cases have several identical loans and nothing on the public index says which was paid.
The paper document may say. They should count as "cannot be known", shown openly, not as passes.

**What the trade does.** [Oklahoma's title standards](https://www.courtrules.net/oklahoma/oklahoma-title-examination-standards/sec-24-4-1) accept a release that identifies its mortgage with reasonable certainty,
despite small errors. The [Census Bureau's record-matching work](https://www.census.gov/content/dam/Census/library/working-papers/2006/adrm/rrs2006-02.pdf) sorts pairs into match, review and no match, and pairs one to one. Piece 7 uses both ideas as
plain rules. No published title-company procedure for payoffs without a reference was found.

## How search works here

**Parquet in plain words.** Our files store each column separately, in blocks of rows, and each block notes its lowest and highest value. If a file is sorted
by name, the computer reads only the block that could hold your name. If it isn't, it reads the whole column.

Measured on 10.6M of our own rows:

| | Sorted by name | Not sorted |
|---|---:|---:|
| Find one name | 2.9 MB, 0.09 s | 129 MB, 0.44 s |
| Read everything | 384 MB, 2.8 s | 519 MB, 3.1 s |

So searching the sorted column is cheap and any other column is expensive. The fix is to keep a copy sorted for each way we search: by name, by address, by record.

| Option | Verdict |
|---|---|
| One mentions table in three sort orders | **Build.** 0.017 s for any value on 10.6M rows |
| Read straight from storage | **Build.** About a second and a tenth of a cent, against a $3 download |
| Stopping at hubs | **Must have.** One address carried 6,333 names. Without a limit, one search returned 42,452 results instead of 325 |
| Fuzzy names | Keep what we have. DuckDB's own text search found 6 of 10 typos |
| A graph database | Not needed. Two steps took 0.023 s in plain SQL. DuckPGQ is a research project and Kùzu was archived in 2025 |
| ClickHouse, Postgres | Not tested. Each adds a server to run and pay for |

## Free data, ranked by records per hour of work

Rates are estimates.

| # | Source | Records | Piece |
|---|---|---:|---|
| 1 | Connecticut liens and loan filings, blocked by one bug | about 760,000 | 4 |
| 2 | King County WA sales, stored but unused | 2.45M | 11 |
| 3 | 138 owner lists, stored but unused | 6.45M | 11 |
| 4 | EPA and mine safety penalties, stored but unmatched | 95,686 | 1 |
| 5 | Colorado trade names, new | 291,082 | 4 |
| 6 | California labor and Utah court judgments, unmatched | 53,212 | 1 |
| 7 | Recorded judgments in FL and Erie NY, unmatched | about 2.3M | 1 |
| 8 | Nonprofit officers | 59 files, 1 stored | 4 |

Row 7 is slower per hour but most valuable: those are judgments, and the rest are mostly names.

- **Mortgages before 2017:** New York City, Philadelphia and Duval already go back. Tie the ones we have to parcels first (piece 10).
- **The largest counties:** no new free bulk source was found.
- **Your new sources from 25 December** (benefit plans, EPA sites, San Diego, Texas operators, tax preparers) are stored but not on `main` yet.
- **Not searched again:** OSHA, bank regulators, layoff notices and death indexes.

## Decisions

Each needs a yes, a no or one short answer.

**Brandon**

| # | Question | Recommendation |
|---|---|---|
| 1 | Merge PRs 318, 317, 314 and 320 when their checks pass? | Yes. Six pieces wait on them |
| 2 | Pay about $6 a month, plus up to $30 once, for a second copy of the data? | Yes |
| 3 | Protect the main branch, so checks must pass? | Yes |
| 4 | Keep the private test cases in private storage, with public logs showing counts only? | Yes |
| 5 | Download the federal bankruptcy file by hand (887 MB)? | Yes, when piece 9 is ready |
| 6 | Accept "paid, by matching parties" when only one answer is possible? | Yes, always labelled |

**Trey**

| # | Question | Recommendation |
|---|---|---|
| 7 | Approve the rules for eight states, one page each? | Yes. An hour or two of his time does more than any new source |
| 8 | Does a sold New York City tax lien rank ahead of mortgages? | Probably yes; his call |
| 9 | May a person's full three-word name in the same county be a "review" match? | Yes, if only one owner has that name |

**A lawyer.** This is not legal advice.

- Are you and Trey one business, or do you supply data to him? Data-broker laws in [California](https://privacy.ca.gov/drop-for-data-brokers/), [Vermont](https://legislature.vermont.gov/statutes/section/09/062/02430) and Texas turn on
  facts like this.
- Is Trey a debt collector under the [federal law](https://www.law.cornell.edu/uscode/text/15/1692a) for consumer judgments? Business debts fall outside it.
- May we use Washington's 2.57M statewide court judgments? The reader is built and switched off, because court policy puts bulk data under a contract. It is the largest judgment list we know of.

## What was not confirmed

- Sizes for the full mentions table come from business lists. County records may compress differently.
- Reading part of a file from Cloudflare R2, and a two-step search over storage, were not tested.
- Live storage settings and whether alert messages reach anyone were not checked.
- The best-case scores are arithmetic from the audit's miss counts. The audit was not run again.
- The audit's private case files were not seen. They are not on the branch.
