VERSION 2 READY

The next five pieces, 20 to 24, are in [next_five.md](next_five.md). Overnight work for every session, and the counties
ranked by what they would add, are in [night_queue.md](night_queue.md).
Forty ranked jobs for the week after are in [next_week.md](next_week.md).

# Fifteen sessions of work

Version 2, 2026-12-27. Planning only: this research merged, loaded and deleted nothing.

**What changed.** The test goal is now 95%. Three hidden priorities, federal records, documents and company people were added.
Pieces 2, 3, 10, 13 and 14 keep their title, files and scope; anything new for them is marked **Added in version 2**. Piece 11 is
now federal records, and the old piece 11 is piece 19.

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
5. **95% is realistic for judgments, bankruptcies, and people and companies.** Lien order, tax sales and mortgages are borderline.
   Title reports stop near 89%, because some payoffs don't say which loan they paid.
6. **Some federal records do have a unique key.** A court plus its case number, and a company's tax number (EIN), both tested well.
   Neither points straight at a parcel. **For people, two names together does:** 6,021 joint bankruptcies tied to a home the same two people
   co-own, about 1.4% wrong. One name alone is about 68% wrong (sampled, 10 counties).
7. **Documents can be searched with plain code and no AI key.** On 29,669 pages a search took under 0.001 s (sampled).
   The free ones are court papers and sale notices. Recorded mortgages mostly have to be bought.

### The hidden top three

These came from a reviewer who was not shown your priorities or this plan. The first two were reproduced on made-up data. How often each
happens in real records is not known.

| # | Hidden problem | What was seen | Piece |
|---|---|---|---|
| 1 | **A paid judgment can show as unpaid** | A satisfaction with the same people and parcel was on file, but it cited no document number. The answer was "no release found, $25,000 recoverable" | 7 |
| 2 | **Equity can be called known when it isn't** | A $180,000 mortgage in the debtor's name had no parcel number. The answer was $200,000 of equity, with no warning. One mortgage anywhere in a county marks the whole county as checked | 7 |
| 3 | **"Nothing changed" can mean "we stopped looking"** | No recorder index has an automatic refresh, and the recheck before an offer doesn't say so (read in the code) | 12 |

Until these are fixed, check by hand for a satisfaction and for mortgages before paying for a judgment.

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
| 9 | The privacy filter misses Social Security numbers in sentences | "Social Security Number is 000-12-3456" passes through unchanged (checked, made-up text) | No document text can be stored safely |
| 10 | Legal questions sit unanswered | `reports/Legal reads needed.md` has no answers recorded | See "Decisions" |

Already covered, so not planned: where each fact came from, blocking bad refreshes (PR 314), privacy filters,
aliases, reports as of a past date, and search speed on a local copy (PR 320).

## The pieces

Fifteen sessions, nineteen pieces. One session does 8 and then 9. Pieces 17 to 19 go to whichever sessions finish first.

| # | Piece | Session | Can start | Hours |
|---|---|---|---|---:|
| 1 | Put recorded judgments into the weekly match | Weekly debtor-property match | on PR 318's branch | 5 |
| 2 | Fix the connection search and finish fast search | Search indexing optimization | started | 5 |
| 3 | One big table of every mention, read from storage | Data coverage by item type in America | started (PR 330) | 5 |
| 4 | Unblock the loader and add Colorado's lists | US real estate data coverage | on PR 317's branch | 5 |
| 5 | Backup, undo and locks | County data free search adapter | on PR 318's branch | 5 |
| 6 | Hidden parties on every search | Mississippi counties recorder adapter | now | 5 |
| 7 | Never call a paid debt open, or unknown equity known | Free Search Pt 2 | started (PR 331) | 5 |
| 8 | Accuracy tests at 95% that can't slip | Fix test_resolve leaking state | after its payoff links | 5 |
| 9 | Paid, vacated, expired and dismissed statuses | same session as 8 | after piece 8 | 4-5 |
| 10 | Tie mortgages to parcels | Fable-level amplification opportunities | started | 5 |
| 11 | Make federal records match a person or property | Equity repo merge session 2 | now | 5 |
| 12 | Alarms someone reads, and honest rechecks | Schema drift and data damage | on PR 314's branch | 5 |
| 13 | State rules, payoff and renewal calendar | US real estate data coverage gaps | started | 5 |
| 14 | Lawyer packet that shows data dates | County data inventory check | started | 5 |
| 15 | Searches for unusual links | The planning session | now | 4-5 |
| 16 | Search inside documents | New session | now | 5 |
| 17 | People behind companies | First to finish | now | 5 |
| 18 | Test every state | Second to finish | now | 5 |
| 19 | Use the 138 unread owner lists | Third to finish | after piece 1's first step | 5 |

"Started" means the work was handed to a session on 2026-12-27; only pieces 3 and 7 had a pull request when this was written.

**Total:** about 95 hours of session work (estimate). One CI run takes about 83 minutes, so open small pull requests early.

**The core stays shared.** Brandon and Trey use the same facts. Trey's own limits (minimum debt, states, lien order choices) belong in settings
files, never in the code or the stored data, so a future customer can have different ones.

### Who owns which files

No two pieces edit the same file at once. Where a file is listed twice, the order is given.

| # | Owns |
|---|---|
| 1 | `matching/resolve.py`, new `config/match_sources/`, `config/debt_kinds.yaml` |
| 2 | `search.py`, `search_index.py`, `search_timing.py`, `docs/search.md` |
| 3 | new `mentions.py`, `remote_lookup.py`, `docs/mentions.md` |
| 4 | `lake.py`, `lake.yml`, `hosted_recorders.yaml`, `irs_990.py`, `richmond_civil.py`, `ct.sots.liens.yaml`, new `lien_no_parcel.py`, new Colorado config |
| 5 | `lake_sync.py`, `match.yml`, `matching/decisions.py`, new `backup.py`, `backup.yml` |
| 6 | new `connections.py`, `config/link_rules.yaml`, `mcp_server.py` |
| 7 | `matching/release_links.py`, `matching/equity.py`, `forensic.py`, `court_judgments.py`, `collect_grade.py`; then, on top of piece 2's branch, only `JUDGMENTS_SQL` and `store_recorder_coverage` in `search_index.py` |
| 8 | `audit.py`, `audit_software.py`, new `tests/accuracy/`, `accuracy_floors.yaml`, `accuracy.yml` |
| 9 | `adapters/liens.py`, the ACRIS, NY tax warrant and Philadelphia deed configs, `bankruptcy_facts.py`, `matching/bankruptcy.py` |
| 10 | `deed_links.py`, `deed_links.yaml`, new `mortgage_links.py` |
| 11 | new `federal_keys.py`, `config/federal_keys.yaml`, `docs/federal_keys.md` |
| 12 | `nightly.yml`, `refresh.yml`, `refresh.py`, `adapters/health.py`, `health_history.py`, `lead_recheck.py`, `watch.py`, `docs/ops/` |
| 13 | `sol.yaml`, `state_rules_proposed.yaml`, `state_rules_page.py`, `collect.py`, `matching/gate.py`, new `payoff.py` |
| 14 | `claim_package.py`, `title_report.py`, `lead_export.py`, `ledger.py`, `deal_ledger.py`, new `freshness.py` |
| 15 | new `correlations.py`, new files in `config/searches/` |
| 16 | `privacy.py`, new `documents.py`, `pdf_text.py`, one new migration and its lines in `schema/catalog.py` |
| 17 | `adapters/licenses.py`, new files in `config/licenses/` |
| 18 | new `tests/formats/`, new `quality/drift.py` and its config |
| 19 | parcel, roll and sale configs of the unread lists, new files in `config/match_sources/owners/` |

`adapters/registry.py` and the generated coverage pages are shared: add your own lines only, and regenerate the pages last.

### Rules for every session

- Pull the latest `main`, then check open pull requests and branches for the same files or source names.
- If a pull request you depend on is not merged, build on top of its branch and say so.
- Open a pull request early and add to it. Do not merge it.
- Do not delete or reload stored data, publish the shared index, or start a full 78-state match without Brandon's yes.
- Do not download the shared search index (34 GB, about $3) without Brandon's yes. Use synthetic data or a few stored files.
- No AI in the product and no AI key. No real person's name or address in the repository, a pull request or a log: it is public.
- Public and free sources only. Respect robots.txt and site terms. No CAPTCHA or login workarounds. Contact nobody.
- Never store Social Security numbers or birth dates.
- Changes under `ci/`, `.github/`, `tests/golden/`, `Makefile`, `pyproject.toml`, `config/sol.yaml`, `config/rules.yaml` or
  `config/doc_types.yaml` need Brandon's review.
- Do not message other sessions.
- **When a step is blocked:** try one other allowed way. If that fails, write down what stopped it, go to the next step, and come back at the end.
  Do not wait for an answer. Put questions in the pull request.
- **Prove each step before the next one:** a test that failed before and passes now, or a count from real data.
- **When you finish early:** do your early-finish list, then take the first unclaimed piece from 17 to 19. Check for its branch first.
- Finish with what was measured, what was not, and what needs a decision.

---

## 1. Put recorded judgments into the weekly match

**Why.** The match reads three Florida counties' records and skips Duval (1,853,256 judgment filings), Santa Rosa (119,812),
Brevard (74,705) and Volusia (65,901). Erie NY (88,943) is skipped too. From a sample, about 9,000 Duval filings
since 2016 name a company that also owns Duval land (estimate). These records print no debtor address,
so companies reach grade B at best, and people stay grade C unless you decide otherwise.

**Who.** Weekly debtor-property match: it wrote PR 318. **Depends on** PRs 318 and 317.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 1: put recorded judgments into the weekly match.

1. First hour, as its own small pull request: let resolve.py read extra debtor and owner sources from config/match_sources/debtors/ and config/match_sources/owners/, one file per state, added to the STATES table. Piece 19 waits for this.
2. Add the recorder judgment, tax lien and lis pendens documents of Duval, Santa Rosa, Brevard, Volusia, Indian River and Osceola FL and Erie NY. Use debtor_doc_types so deeds and mortgages are never read as debts. Confirm which party side is the debtor from each county's fixtures.
3. Then add lists stored but never matched: EPA administrative orders, mine safety penalties, California labor judgments and Utah court judgments. Find their exact ids and branches first.
4. Measure matches before and after, by rule. Same name and same county makes a company grade B and a person grade C. Do not change that.
5. Hand-check 50 new company matches and report how many are right.

You own src/equity/matching/resolve.py, config/match_sources/ and config/debt_kinds.yaml. Do not edit equity.py, graph.py, search files or owner configs.
Done when: Florida runs inside the time and disk limits, no existing match is lost without a reason, and the 50 checks are reported.
If the disk or time limit stops a state, split it by county and report the size.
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
Added in version 2: ignore punctuation when parcel numbers are compared (resolve.py already does). Boone IL goes from 0% to 97% of sale rows matched. Do not start this if step 6 is not done. Piece 7 will edit JUDGMENTS_SQL and store_recorder_coverage on top of your branch, so leave those two alone.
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
Added in version 2: keep the federal case number, company number and tax ID as their own kinds of value where a source prints them. Piece 11 needs them.
If you finish early: add a second state, then update one source without rebuilding the rest.
```

## 4. Unblock the loader and add Colorado's lists

**Why.** One bad file stops a whole source. Connecticut liens stop on a release that names no parcel. Nonprofit officers stop on one zip file
Python can't open (1 of 59 parts stored). Richmond GA judgments stop on one busy day, with 2,809 days waiting. Connecticut alone should add up
to 850,000 rows. Colorado's charity file is public domain and holds about 736,000 person-and-organization pairs, with tax IDs.

**Who.** US real estate data coverage: it owns PR 317.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 4: unblock the hosted loader and add cheap lists.

Facts: in GitHub run 52108960986, 26 builds ended rc=1 while all 21 jobs showed success. The reason is never printed.
1. Print the end of a failed build's log and mark that job failed. Make sure the log cannot print people's names.
2. Let a build record a bad part and go on to the next. A source with skipped parts must never be marked finished.
3. Stop retrying sources that answer 403 (Utah County UT) or that need a file downloaded by hand (Texas and California unclaimed property).
4. Fix ct.sots.liens (a partial release with no parcel breaks a V0004 check; put any new code in its own module, because piece 9 owns adapters/liens.py), us.irs.990_officers (the 2020 CT1 zip) and ga.richmond.civil_judgments (2018-04-18 has more than one page).
5. Add Colorado trade names (data.colorado.gov u7sb-g482, 291,082 rows) and charity people (mr4v-jz8u, 3,487,726 rows; keep one row per person, role and organization, about 736,000). Both are public domain. Do not store phone numbers.
6. Move slow county loads that chat sessions now run to the hosted loader, except Tyler sites. Check that GitHub can reach each one, and that no session is still running it.

I approve running the loads for the sources in steps 4 and 5. You own lake.py, lake.yml, hosted_recorders.yaml and those sources' files. Do not edit resolve.py, lake_sync.py or search files.
Done when: a planted bad part does not block the rest, a planted failure turns the job red, and stored counts match the state's own totals.
If a source refuses, stop that source and go on to the next.
If you finish early: work through the other rc=1 sources.
```

## 5. Backup, undo and locks

**Why.** The data lives in one storage bucket. Uploads replace files and deletes can't be undone. Two sessions loading the same source
overwrite each other silently, which has happened. Size is about 330 GB; a second copy on Cloudflare R2 is about $5 to $6 a month,
plus up to about $30 once to copy it (estimates).

**Build on** PR 318's branch: it edits `lake_sync.py`.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 5: make lost data recoverable.

1. Measure the exact size and file count of the bucket, then price a second copy with current public prices.
2. Build src/equity/backup.py: copy only new or changed files to a second store, keep replaced versions for 30 days, and check each copy by checksum.
3. Build a restore command for one source, for one date. Test it on a made-up source: delete, restore, compare byte for byte.
4. Add a lock per source, so a second load of the same source is refused and told who holds it. Locks expire. Test two writers at once.
5. Save the contact log, deal ledger, watchlist and suppression list to a private place in the bucket, never in the repo. First confirm from the code and docs that the bucket is private. Ask me before the first upload.
6. The weekly match restarts match_decision_log each run, because it never downloads the old one. Confirm this, then fix it so a person's decision survives.

You own lake_sync.py, match.yml, matching/decisions.py, and new backup.py and backup.yml. Do not copy, delete or change real stored data until I approve the cost and the account.
If the account or cost is not approved: finish everything against a local folder, so only the switch is left.
If you finish early: a monthly automatic restore test.
```

## 6. Hidden parties on every search

**Why.** Trey's example: another name on an unrelated document turned out to matter. You asked for this on every search, not as a separate one. The
answer should be the connection itself, not a stack of documents. A shared name is never proof that someone owes.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "How search works here" apply. You are piece 6: show hidden parties on every search.

1. Write config/link_rules.yaml: the link types and five fixed strengths. 1 owes (named on the same debt); 2 same record (tied, not shown to owe); 3 same identity (matcher grade A); 4 review (grade B); 5 lead (shared address or name only, never followed further). A path is as strong as its weakest link. Proof: a test per rule.
2. Build connections.py on synthetic data: for a debt, name, parcel, case or document, find everyone connected within two steps. Cover co-debtors, co-borrowers, co-signers, spouses and co-owners on title, trustees, the debtor's companies and their officers, successor companies, shared addresses, and anyone who got land from the debtor from 180 days before to 365 days after the debt. Proof: one scenario for each.
3. Store the links as data, like a chain of title: from, to, type, strength, document reference, dates. Proof: every link can be found again from its reference.
4. Hubs (agents, lenders, attorneys, anything on more than 50 records) are listed but not followed. Proof: a debtor whose agent serves 300 companies is still found.
5. In mcp_server.py, add a short "related names" block to every search, judgment and parcel answer: at most 10 links, strongest first, with a count of the rest. Proof: the block stays under 400 tokens.
6. Read piece 3's docs/mentions.md (PR 330) and support both that table and the current index. If piece 3 has no data yet, stay on synthetic data.

Never say someone is liable and never make up a score. Reuse the logic in matching/graph.py; do not edit it. Write down the one line search.py needs to show the block on the command line: piece 2 owns that file.
You own connections.py, link_rules.yaml, mcp_server.py and their tests.
Done when: every search answer carries the block, and namesakes never rise above "lead".
If you finish early: a one-page printout per debt.
```

## 7. Never call a paid debt open, or unknown equity known

**Why.** This is hidden priorities 1 and 2, and both mistakes make a bad deal look good. The first part is built: PR 331's rule was right on 345 of 354
scored payoffs (97.5%), against 65% for today's rule. If every payoff it couldn't score were wrong, it would be 89.6%.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "The hidden top three" apply. You are piece 7. Keep going from your PR 331.

1. Wire release_links into matching/equity.py (on top of PR 318's branch) and forensic.priority_stack, so both agree. Count the mortgages in Philadelphia that change, and hand-check 40.
2. Paid judgments: for each open judgment, look for a later satisfaction or release in the same source that shares the debtor and creditor, or the debtor and parcel, and cites nothing. Store possible_satisfactions (a list of references). Never close the debt and never drop the lead. Proof: a made-up judgment with an uncited satisfaction stops passing; one naming another creditor and parcel does not change.
3. Known equity: replace the county yes/no in store_recorder_coverage with the first and last mortgage date and the share of mortgages tied to a parcel. Store mortgages_checked_from. When coverage is not good enough, equity reads "at most $X, mortgages checked from DATE". Proof: one mortgage on another parcel no longer makes a county "checked".
4. List the mortgages in the debtor's name that have no parcel, next to the equity.
5. Count how many real leads change, by county, from stored files. This is the number nobody knows yet.

You own release_links.py, equity.py, forensic.py, court_judgments.py and collect_grade.py. For search_index.py, branch from piece 2's branch and touch only JUDGMENTS_SQL and store_recorder_coverage. Piece 13 owns collect.py and will show your two columns.
If PR 318 or piece 2's branch is not usable: build steps 2 to 4 as their own module with tests, and leave the wiring for last.
If you finish early: count judgments recorded twice. A re-recorded judgment is counted as two debts today.
```

## 8. Accuracy tests at 95% that can't slip

**Why.** The audit has 600 cases, only for New York City and Philadelphia, and nothing runs it automatically. Two of its own rules need fixing:
a dismissed bankruptcy always counts as wrong, whatever the software says, and one Philadelphia payoff can close every loan from that lender.
It also never asks the two questions that matter most: "do we have data here?" and "how current is this answer?"

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "Getting to 95%" apply. You are piece 8: turn the accuracy audit into tests that can't slip. Finish your New York payoff links first, then start from branch claude/amazing-cerf-rgtquz.

1. The 600 private case files are not on that branch. If you don't have them, say so in the pull request and go on with steps 2 to 4. Never put them in the repo, a cache or an artifact.
2. Fix the audit: list every miss in a case, not only the first; let a bankruptcy pass when the software states the outcome; make a Philadelphia payoff close one mortgage. Four results: right, wrong, honest "unknown", and "unknown" when we did have the data. Always print the "cannot be known" share next to the score, and never count it as right.
3. Fast set, on every pull request: about 60 made-up cases, at least one per known cause, inside the normal tests. Include a paid judgment with an uncited satisfaction and a county with no data.
4. A floor per kind in config/accuracy_floors.yaml that can rise but not fall. Proof: a rule broken on purpose fails the check.
5. Full set, nightly, from main only: read just the stored rows the cases need, kept private. Print counts per kind and cause. Never a name, address or case id, and no error text that could hold one. Hold out 30% of cases by hash and report only their score.
6. New kinds, 20 cases each, with the answer written down from the public record before the software runs: do we have data here, how current is it, who else is liable, who holds the debt now, gaps in the chain of title, foreclosure stage.
7. Add Trumbull County OH: 50 cases, answered from the auditor's transfer file and tax roll, not from our index.

You own audit.py, audit_software.py, tests/accuracy/, accuracy_floors.yaml and accuracy.yml. Do not change matcher or search rules: list what to fix.
If a public site needs a login or refuses, swap that case and report how many were swapped.
If you finish early: go straight to piece 9.
```

## 9. Paid, vacated, expired and dismissed statuses

**Why.** These account for about 73 of the 279 misses. New York prints the date a tax warrant was vacated or expired, and we don't use it.
Sold tax liens load as "other", so they never appear in the lien list (39 misses). Philadelphia Land Bank deeds do the same (6).
Our bankruptcy data shows a dismissed case only as closed (17).

**Who.** The same session as piece 8, right after it. PR 317 and PR 329 also edit `adapters/liens.py`, so build on whichever is newest.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 9: make every debt show the status its source prints. Do this after piece 8.

1. New York State tax warrants: store the closing reason and date the State gives (vacated, expired, satisfied). Do not turn them all into "released".
2. New York City: load the sold tax lien certificate (TLS) as a tax lien with its holder, closed by its discharge. Do not decide its rank against mortgages: show it as "rank not decided" until Trey answers.
3. Philadelphia: map DEED LAND BANK, and list every other code that lands in OTHER, with counts.
4. City judgments (OATH): find why 8 were never loaded and how old the stored copy is. Propose a refresh schedule.
5. Go through every debt source. List each one that prints a status or closing date we ignore, then fix the ten largest.
6. Bankruptcy: use the dismissals and discharges already in the court feeds, and fix bankruptcy_facts, which runs out of disk (PR 320 describes it).
7. Say which sources must be reloaded for the fixes to show, and ask before reloading.

You own adapters/liens.py, ny.nyc.acris.yaml, ny.dtf.tax_warrants.yaml, pa.philadelphia.rtt.yaml, bankruptcy_facts.py, matching/bankruptcy.py, and the configs you fix in step 5 (skip ct.sots.liens). Do not edit search.py, forensic.py or resolve.py.
If a source must be reloaded to prove a fix, prove it on one stored file instead and list the reload.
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
Added in version 2: also count the deeds and mortgages that cover several parcels, and link all of them, never only the first.
If you finish early: West Virginia counties, Chester PA and DeSoto MS.
```

## 11. Make federal records match a person or property

**Why.** You asked if anything unique ties a federal record to a person or a property. **Yes, for debts and companies.** A court plus its case number names one
case, and a federal tax number (EIN) names one company. Neither points straight at a parcel. **For people, two names together does.** Two people who
filed bankruptcy together and two co-owners of one parcel matched 6,021 times in 10 counties, with about 1.4% wrong. One name alone is about 68% wrong.

**Who.** Equity repo merge session 2.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "Keys for federal records" apply. You are piece 11: make federal records match. The question is not whether they fill a gap. It is how to turn narrow data into something useful.

1. Court + case number: join federal judgments to court dockets and show both names. Proof: 342,912 of 430,832 match, and about 0.07% match when the court is wrong. If it is too slow: use one year.
2. Two names together, the best key for people. First result: 6,021 joint bankruptcies matched to co-owners in 10 counties, about 1.4% wrong. The rule: both full names agree (word order ignored, 2 or more words each), and middle initials don't conflict. The control counts matches to courts in other states. Build it properly, then test a harder control: a nearby court in the same region, because family names cluster locally. Proof: the figures repeat, and 50 matches are checked by hand. Call it likely at 2% wrong or less, never proven. Counties over 2% (Greenville SC 6.9%, El Paso CO 3.4%, Gwinnett GA 3.0%) stay possible unless both middle initials agree. Then use the same rule for two debtors on one judgment against co-owners.
3. EIN: an 11-digit Texas taxpayer number starting with 1 holds the company's EIN in digits 2 to 10. Join it to Form 5500 and IRS nonprofits. Refuse numbers starting with 2: they may hold a personal number. Check the Comptroller's own rules first. Proof: 34,929 shared EINs, a control with the number shifted by one, and 50 name conflicts checked by hand.
4. Federal judgment recorded at the county: same debtor, a shared creditor word, the amount within 5%, and recorded within 2 years after. Try Westchester NY and Warren OH, then Florida. Proof: 50 matches checked by hand, plus a control with creditors shuffled. If there are too few, leave it at likely.
5. Case numbers printed by counties: test Dougherty and Newton GA, Clatsop OR, Calhoun and Williamson TX. "CV" is also a state court style, so number and name must both agree. If none do, record that and stop.
6. Write the rules for proven, likely and possible in config/federal_keys.yaml. Every match shows the fields that matched. These rules never change the matcher's A, B and C.

You own federal_keys.py, config/federal_keys.yaml, docs/federal_keys.md and their tests. Do not edit resolve.py, case_links.py, search files or adapters. Keep downloads under 5 GB.
Never match Fannie Mae, Freddie Mac or Ginnie Mae loan files to county records: their terms forbid it.
If you finish early, in this order: find why judgments from 2022 on have almost no docket match (15 of 11,673); match SBA loans that went bad to owners by name and address; read the HMDA terms, then measure how often lender, amount, tract and year fit only one recorded mortgage (likely at best, never proof); look for land descriptions in federal foreclosure suits.
```


## 12. Alarms someone reads, and honest rechecks

**Why.** 115 alert issues are open and none was ever closed. The nightly check was cut off on 25 and 27 December. The refresh keeps failing
at one step, where the sale-listing code asks for a column that some files don't have (`superseded_at`). And hidden priority 3: the recheck
before an offer can say nothing changed when that county hasn't been read again.

**Build on** PR 314's branch.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 12: make failures impossible to miss and quick to read.

1. Fix the refresh crash in listings() in refresh.py (missing column "superseded_at"). Replay the recent failed runs to prove it.
2. Split the nightly source check so it finishes in under 2 hours.
3. Keep one alert issue that updates itself: the worst problems first, grouped by cause, and closed when clear. Do not close the 115 old issues: give me the list first.
4. Alert when a scheduled job is cancelled, late, or finishes without doing anything.
5. In lead_recheck.py and watch.py, print one line per source behind the answer: "checked through DATE" or "not checked since DATE". Never print "nothing changed" when no source covers the period. Use piece 14's freshness.py if it exists; otherwise read the stored state files yourself.
6. For each change, say whether it adds a new record, changes an existing one, or both.
7. Add the watchlist to a schedule only if its results can stay private. The repo and its logs are public.
8. Write docs/ops/runbook.md: what runs when, how to tell it worked, and what to do when it didn't, for someone who has never seen the project.

You own nightly.yml, refresh.yml, refresh.py, adapters/health.py, health_history.py, lead_recheck.py, watch.py and docs/ops/. Do not edit lake.py, lake.yml, match.yml or lake_sync.py.
Done when: a cancelled job and a failed source each raise one clear alert.
If a workflow change needs review, open it as its own pull request and go on.
If you finish early: list the stalest counties behind open claims, then sort the 278 failing source checks by cause, then propose how to split the 83-minute CI run.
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
Added in version 2: in collect.py, when the judgments table has possible_satisfactions, the standing check says "possible satisfaction, uncited" and not "no release found". When it has mortgages_checked_from, equity says "at most". Piece 7 adds both columns, so test with made-up rows. "Still collectable" may rest only on recorded facts: a satisfaction, release, renewal, discharge, or an expiry date set by an approved rule.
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
Added in version 2: say "no data for this county" when that is the reason a section is empty. Never leave it blank or say "none found". Piece 12 will reuse freshness.py, so push it first.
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

Check config/searches/ first and do not rebuild what exists. Write and test on synthetic data, then try each on a few stored files. Say which ones still need a check on the full index. Results go to data/derived, never the repo.
You own correlations.py and new files in config/searches/. Do not edit existing searches, search.py or forensic.py.
Done when: each search has a synthetic test that finds the link and one that rejects a namesake.
If you finish early: count how often names or captions print "guarantor", "spouse of" or "successor to". Our data marks every judgment debtor "principal" today, so a real count tells us if those roles can be filled.
```

## 16. Search inside documents

**Why.** You asked for this without an AI key, laid out so Claude can read it fast. On 29,669 pages, a search took under 0.001 s and ten results came to about
750 tokens (sampled). **Time matters:** Utah's courts post judgment papers and later remove them. We read 41,087, kept the key fields and dropped the text.

**Who.** A new session.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "Searching inside documents" apply. You are piece 16: make documents searchable, page by page.

1. Fix strip_private in privacy.py for running text first. It misses "Social Security Number is 000-12-3456", "SSN of the Defendant is ...", a bare number in a sentence, "last four digits ... are 3456", "Birthdate:", "DOB: 2 January 1970" and "born on the 2nd day of January, 1970", and it drops line breaks. Proof: a made-up test set with zero leaks, and today's privacy tests unchanged. Store no text until this passes.
2. Check whether text we already store has the same leak: count matches per source and print counts only. Report it; change nothing.
3. Add two tables: document (source, case or instrument, link, file hash, page count, how obtained) and document_page (page number, text, method, filter version). Never store the PDF.
4. Read text with pypdf or pdfminer. Do not use PyMuPDF: its licence and a package it installs break our rules. Mark pages with no text as needs_ocr. No OCR: that is Brandon's decision.
5. Keep pages in Parquet and build a local SQLite FTS5 index from them. Commands: "documents find" gives a short quote, reference and page; "documents page --around 1" gives a page and its neighbours. Proof: 50 known phrases land on the right page, and an answer stays under 1,000 tokens.
6. Prove it on public federal court opinions from GovInfo, a few hundred at most. Then prepare Utah: civil cases only, never family, juvenile, criminal, probate or sealed. Its reader is on branch claude/parcel-owner-layers-179800963718845. Do not store Utah text until Brandon says yes.
7. Pull facts with their exact quote and page: joint and several liability, guarantor, interest rate, amount, case number, book and page. Proof: every quote is found word for word in the page. Hand-check 50 per field and publish only fields that are 95% right.

You own privacy.py, documents.py, pdf_text.py, one migration and its lines in schema/catalog.py. Do not edit search files or mcp_server.py: piece 6 owns it, so write down the two tools to add.
If GovInfo refuses: use PDF sale lists we already read. If step 1 can't reach zero leaks: stop at a working search on made-up pages.
If you finish early: a command that adds Trey's own copy of a mortgage or note and links it to the recorded document.
```

## 17. People behind companies

**Why.** You asked for LLCs to be chased as hard as the counties. These public lists name owners and officers: about 1 million owner names (estimate). No new free
statewide officer file was found, and AL, GA, NC and NJ stay the holes among Trey's states.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" and "Company people, state by state" apply. You are piece 17: add the people behind companies. If another session has a branch for this, take the next piece.

1. Read the terms of each source first and write down the link. Skip any that bars this use.
2. Add ArcGIS reading to adapters/licenses.py, reusing adapters/arcgis.py. person_lists.py can read ArcGIS but stores no company, so the link would be lost. Proof: a made-up row gives a company, a person and a role.
3. Statewide files first: Oregon nonprofit officers (data.oregon.gov 8kyv-b2kw), Oregon new companies (esjy-u4fc), New York City contractors' people (2sps-j9st, 64,499 rows, no address), California alcohol licences (daily file), Michigan liquor licences.
4. Then the lists: Los Angeles County business names (291,757), Las Vegas (214,263), Miami-Dade (183,270), Long Beach (180,707), Broward (80,000: check it isn't cut off), Sacramento (59,722), Virginia Beach (43,536), Anaheim (14,702).
5. Never store phone numbers or emails. Split "name - title" only when the title is on a fixed list.
6. For each: stored rows equal the source's own count that day. Then report how many stored debtors gain a company, by grade.

You own adapters/licenses.py and new files in config/licenses/. Colorado belongs to piece 4. Do not edit resolve.py or person_lists.py.
Build and test every reader first. Loading them needs Brandon's yes: list the sizes and ask once, in the pull request.
Leave out Alaska: its site refuses automated access. If a source refuses, record it and go on.
If you finish early: the newest Medicare owner files (company owners with percentages), one file of each type only, not the old versions.
```

## 18. Test every state

**Why.** The audit speaks for two cities. Our 3,370 sources use 118 kinds of reader. Fifty test sets would cover 93.6% of the records, 81.7% of the sources and every
state. But one county per vendor is not enough: 237 recorder sources use 219 different code lists.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" applies. You are piece 18: test every way records are stored. If another session has a branch for this, take the next piece.

1. Every registered source already has a saved sample and a contract test. Read tests/adapters/ first and build on it.
2. Write tests/formats/sets.yaml: about 50 sets by reader, with the sources and records each covers. Proof: a test recounts the share covered from the repo.
3. For each set, write by hand what the raw sample says: fields, who is debtor and creditor, dates, amounts, parcel. Largest first: ArcGIS parcels, tax lists, sales, Acclaim, Tyler, CourtListener. Proof: swapping two parties or two codes fails the test.
4. Codes, for every county: list each document code that lands in "other" while its name says deed, lien, release or judgment. In a sample, 4,077 of 205,112 documents did. Proof: a new unknown code fails, with its count.
5. Build quality/drift.py: parcel match rate against last time, a code that stops while a new one starts, share of documents with both parties, placeholder dates, releases per mortgage by year. Proof: each check catches a planted case. "Could not read" is never "passed".
6. State rules: test the states with a time limit at its exact last day. For the rest, test that the answer is "rule missing".
7. Propose CI in 8 parallel parts, as its own pull request for review. Goal: under 30 minutes, same coverage.

You own tests/formats/, quality/drift.py and its config. Do not edit adapters, matching, refresh.py or the other quality files (PR 314). Replace every real name in a sample. Keep structure scores and accuracy scores apart.
If a site refuses a new sample: use stored rows with the names replaced, or list the set as untested.
If you finish early: the next ten kinds of reader.
```

## 19. Use the 138 unread owner lists

**Why.** 138 stored parcel lists with 6.45M owner rows are in no match run. The largest are Bexar TX (723,652), El Paso CO (416,142) and
Rutherford TN (181,206). King County WA sales (2.45M, with names) are stored but not registered.

**Depends on** piece 1's first step. Check PR 329 first: it registers 198 more sources.

```text
Repo brandonoscar/equity. Read docs/fifteen_sessions.md on branch claude/sweet-sagan-tgmsto: its "Rules for every session" apply. You are piece 19: make every stored owner list part of the match.

1. List every stored source with owner rows that no match run reads, largest first, with the branch that holds its config.
2. Register the missing configs. Skip any source held for its site's terms, and any marked as a duplicate.
3. Add them through files in config/match_sources/owners/, which piece 1 creates. Until that exists, do steps 1 and 2 only.
4. Where a county and a statewide list overlap, prefer the one with owner mailing addresses, and tell me each choice.
5. Add King County WA sales and Cook County IL mortgages 2011-2015. Cook has no payoffs here, so mark those "open or paid unknown".
6. Run three states before and after, and report new matches by rule.

You own the parcel, roll and sale configs of those sources and the new owners files. Do not edit resolve.py, debtor lists or loaders.
Done when: unread owner rows fall from 6.45M to under 1M, and the coverage pages are regenerated.
If a stored list has no names, write it down and skip it.
If you finish early: list the stored sources whose code is on no branch at all.
```

---

## Next in line

- **More test places:** Sussex DE and Utah County UT, after piece 8.
- **A simple screen for Trey:** search, saved lists, one page per lead, named logins. Wait for piece 1's matches, a hosting price and the lawyer's answer below.
- **Dismissed bankruptcies:** the free court file has every case since 2007 but bars scripts, so it needs your download.

## Getting to 95%

Scores are from the audit of 2026-12-25. The projections are best cases, for New York City and Philadelphia only.

| Kind | Now | Best case | 95%? | What it takes |
|---|---:|---:|---|---|
| Clean people | 100% | 100% | Yes | nothing |
| Money judgments | 72% | 95% or more | Yes | piece 9, plus a fresh copy of the city data (13 cases) |
| Bankruptcies | 66% | 95% or more | Yes | pieces 8 and 9, plus the court file you download |
| People and companies | 82% | 93%, or 98% | Trey decides | piece 2; 98% only if a deed address counts as proof |
| Lien order | 12% | 94-98% | Borderline | New York links, pieces 7 and 9, and Trey's ruling on tax lien rank |
| Tax sales | 30% | about 94% | Borderline | pieces 7 and 9 |
| Mortgages | 34% | 93-95% | Borderline | New York links, piece 7 |
| Title reports | 25% | 86-89% | **No** | New York links, pieces 7 and 9 |

**Why title stops short:** about 11 Philadelphia parcels have a payoff that fits several loans, and nothing on the public index says which was paid.
The paper document may say. They should show as "cannot be known", not as passes.

**What the tests never ask,** by value: do we have data here; how current is it; who else is liable; who holds the debt now; gaps in the chain; foreclosure stage;
one deed over several parcels; who is behind the LLC; did the owner die; is redemption still open; HOA and contractor liens; was the parcel split. Piece 8 adds the first six.

**Free GitHub limits.** Standard machines are free for a public repo. [20 jobs at once on the free plan, 6 hours a job](https://docs.github.com/en/actions/reference/limits).
[Anyone who can read the repo may be able to read its caches](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching), so private cases must never go there.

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

## Keys for federal records

Measured on stored data by a researcher.

| Key | Result | Wrong-match check | Grade |
|---|---|---|---|
| Court + case number | 342,912 of 430,832 judgments tied to a docket (80%). Judgments after June 2021 were nearly all missing; added 2026-12-28 (`docs/federal_keys.md`) | 0.07% with the wrong court. Debtor names agree on 92% | Proven, if names don't conflict |
| EIN inside Texas taxpayer numbers | 34,929 companies shared with Form 5500 | Names identical on 69%, against 0.4% with the number shifted by one | Proven with the same name, else likely |
| Debtor + creditor + amount + date | 4 matches in 3 Pennsylvania counties | 0 with creditors shuffled. Too few to trust yet | Likely |
| Debtor + creditor, no amount | 20 matches | 11 with creditors shuffled | Not safe |
| Two people who filed bankruptcy together, against two co-owners of one parcel | 6,021 cases tied to a parcel in 10 counties (1.5% of the joint cases in those courts) | About 1.4% wrong, estimated from courts in other states. Same middle initials on both: 2,679 cases, about 0.2% wrong | Likely |
| One person's name alone, same counties | 161,533 | About 68% wrong | Not safe |
| MERS loan number, FHA case number | 0 found in a sample of 5.04M county documents | | County indexes don't print them |

Built in piece 11: `docs/federal_keys.md` has the full-run figures, which replace this table.

**The weak spot is people:** 8,354 of 19,023 debtors from the last ten years who aren't marked as companies have a one-word name in the federal file.

**Not tested yet:** home loan data (HMDA), SBA, HUD and USDA loans, land descriptions in federal suits, bankruptcy numbers in county records, how rare a name is.

## Searching inside documents

| Question | Answer |
|---|---|
| What is free? | Utah judgment papers (about 45,000, estimate), federal court opinions, 233 PDF lists we already read |
| What isn't? | Recorded mortgages, notes and guaranties. Most counties sell them or only show them. Trey's own copies would unlock more of his list than any free source |
| Do they hold text? | 90% of 394 Utah PDFs did; 6% of pages were scans (sampled) |
| Which search? | SQLite's built-in text search: under 0.001 s, exact phrases, nothing new to install. DuckDB's took 0.02 to 0.05 s and can't do exact phrases |
| Size | Under 1 KB a page stored, about 3 KB a page for the local index |
| Scans | The older, non-AI Tesseract engine got 97% of letters right on clean pages and 93% on poor ones, but only 84% of numbers on poor ones. Good for finding a page, never for an amount |

## Company people, state by state

Checked against the repo's notes, open data catalogues and the sites that answered. "Nothing found" is not proof that nothing exists.

| | States |
|---|---|
| Stored, with officers, owners or agents | CO, CT, DC, IA, NY, OR, PA |
| Stored in part (licences, one city or one kind of company) | CA, DE, FL, IL, LA, MD, MN, MO, RI, SC, TX, VT, VA, WA |
| Free lists to add | CA, CO, FL, MI, NV, NY, OR, VA (pieces 4 and 17); DE, NM later |
| Main registry: paid or by contract | AR, CA, GA, ID, IL, IN, KS, KY, LA, ME, MD, MN, MT, NC, NE, OK, RI, SC, SD, TN, TX, UT, WI, WV, WY |
| Main registry: refused, declined, needs a login or request, or nothing found | AL, AK, AZ, DE, FL, HI, MA, MI, MO, MS, ND, NH, NJ, NM, NV, OH, VT, VA, WA |

If you ever buy one, compare Georgia (about $1,000 plus a monthly fee) and Texas ($1,350) first. Prices come from the repo's notes and were not confirmed.

## Free data, ranked by records per hour of work

Rates are estimates.

| # | Source | Records | Piece |
|---|---|---:|---|
| 1 | Connecticut liens and loan filings, blocked by one bug | about 760,000 | 4 |
| 2 | King County WA sales, stored but unused | 2.45M | 19 |
| 3 | 138 owner lists, stored but unused | 6.45M | 19 |
| 4 | EPA and mine safety penalties, stored but unmatched | 95,686 | 1 |
| 5 | Colorado charity people, new | about 736,000 pairs | 4 |
| 6 | City, county and state owner lists, new | about 1 million (estimate) | 17 |
| 7 | Colorado trade names, new | 291,082 | 4 |
| 8 | California labor and Utah court judgments, unmatched | 53,212 | 1 |
| 9 | Recorded judgments in FL and Erie NY, unmatched | about 2.3M | 1 |
| 10 | Nonprofit officers | 59 files, 1 stored | 4 |

Row 9 is slower per hour but most valuable: those are judgments, and the rest are mostly names.

- **Mortgages before 2017:** New York City, Philadelphia and Duval already go back. Tie the ones we have to parcels first (piece 10).
- **The largest counties:** no new free bulk source was found.
- **Your new sources from 25 December** (benefit plans, EPA sites, San Diego, Texas operators, tax preparers) are stored but not on `main` yet.
- **Not searched again:** OSHA, bank regulators, layoff notices and death indexes.

## Decisions

Each needs a yes, a no or one short answer.

**Brandon**

| # | Question | Recommendation |
|---|---|---|
| 1 | Merge PRs 317 and 314 when their checks pass? 318 and 320 were reported as already approved | Yes. Pieces 4, 9 and 12 build on them |
| 2 | Pay about $6 a month, plus up to $30 once, for a second copy of the data? | Yes |
| 3 | Protect the main branch, so checks must pass? | Yes |
| 4 | Keep the private test cases in private storage, with public logs showing counts only? | Yes |
| 5 | Download the federal bankruptcy file by hand (887 MB)? | Yes, when piece 9 is ready |
| 6 | Accept "paid, by matching parties" when only one answer is possible? | Yes, always labelled |
| 7 | Keep the text of Utah civil judgments privately, after the privacy fix? | Yes, soon: old papers are taken down. Never family or sealed cases |
| 8 | Allow the older, non-AI scan reader? | Yes, only to find pages, never as the only source of an amount |
| 9 | Read a company's EIN out of its Texas taxpayer number? | Yes, companies only |
| 10 | Load the company lists in piece 17? | Yes, for your own use, after each site's terms are read |

**Trey**

| # | Question | Recommendation |
|---|---|---|
| 11 | Approve the rules for eight states, one page each? | Yes. An hour or two of his time does more than any new source |
| 12 | Does a sold New York City tax lien rank ahead of mortgages? | Probably yes; his call |
| 13 | May a person's full three-word name in the same county be a "review" match? | Yes, if only one owner has that name |
| 14 | Does an address printed on a deed prove who someone is? | No: "likely". People and companies then stops at 93%, not 98% |
| 15 | Will he share his own copies of mortgages, notes and guaranties, and what may we spend on copies per lead? | Yes, with a small cap per lead |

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
- How often a paid judgment shows as open, or equity is overstated, in real records. Piece 7 counts it.
- Whether text already stored holds a Social Security number the filter missed. Piece 16 counts it.
- The 50-set coverage figures and the city list counts come from a researcher's count. The Colorado and New York City counts were checked again.
