# What search can reach today, and which gaps are labor

Tags: **[M]** measured here on 2026-12-28 (read-only), **[Q]** quoted from the linked page, **[E]** estimated, method given. File names such as `manifest.json` are scratch files that are not kept in the repo.

Bottom line: two things block search, and only one is labor. The month-old index is blocked by machine, storage speed and approval. The thin links between county documents and parcels are blocked by hands: 128 finished county builds have both the text and a parcel roll stored, and one county has already shown the method works.

## 1. What does the shared search hold, and what does it lack?

### Takeaway

It was exported 2026-11-28 and holds 864 of 3,873 stored sources. It lacks 79% of the judgments and all 285 stored county record indexes. About 96% [E] of the missing sources are finished builds, so they are waiting to be indexed, not loaded.

### Cited Findings

| Records | In shared search [M] | Stored, not in it |
|---|---|---|
| Documents | 80,325,353 | 145.8M in the 2,215 sources read [M]; ~162M in all [E] |
| Judgments | 489,680 | 1,881,642, all 64 sources read [M] |
| Parcels | 133,700,601 | 31.1M [M]; ~46M [E] |
| Names | 272,694,638 | 432.5M [M]; ~458M [E] |
| Court cases | 802,479 | 27.5M [M], mostly federal bankruptcy dockets |
| Document-to-parcel links | 68,358,411 | 85.2M [M]; ~101M [E], nearly all in sales, permit and tax lists |

- [M] 3,009 stored sources are missing. Of the 2,215 whose count file I read, 2,088 are finished and 127 are not; 112 of the 127 are county record indexes (manifest.json, lake_dirs.json, counts).
- [M] Missing folders by kind: parcels 815, last sales 311, delinquent taxes 295, county record indexes 285 (all of them), sheriff sales 71, property sales 59, tax sales 56, civil judgments 20.
- [M] Missing judgments by state: TX 825,054; PA 489,066; OH 348,380; NY 101,244; IN 51,558.
- [M] 430,832 of the 489,680 judgments in the shared copy (88%) are federal. The two large county sets in it, Harris TX and Citrus FL (51,196), carry no amounts (sources table).
- [M] The recorder documents it does hold are New York City (14.0M), Philadelphia (4.4M), Colorado business-loan filings (2.6M), Cook IL for 2011 to 2015 and three small Florida feeds. The Florida and Colorado ones have no parcel links.
- [M] Matching output is there for Ohio only. 19 of the 58 tables today's code exports are absent, among them forced sales, judgment holders, tax sale events and ownership sales.
- [M] The 112 unfinished county builds hold 5,414,555 documents. Six are at least 95% loaded (1,780,629 documents; Erie NY is 3,558 of 3,636 parts) (unfinished.json).

### Inferences

- Estimates: every county, court, judgment and lien source was read, and every other source with a statewide or big-city name. The 794 unread ones are assumed to be like the average small source of their kind.

### Gaps

- Those 794 counts. Kinds are assigned from folder names.

## 2. What stops a refresh?

### Takeaway

Disk, storage speed and the owner's yes. More agents help with none of them. A small private index of judgments, or of a few counties, is possible here tonight. A full one is not.

### Cited Findings

| Limit | Numbers | Stops it? |
|---|---|---|
| Disk | ~145 GB for a full index [Q, [search.md](../../docs/search.md)]; ~154 GB at today's names [E: 730M x 211 bytes]; 60 GB free here | Yes, here |
| Time | ~2.0M small files [E: parts x 0.65 not empty x tables]; 30 to 50 files/s [Q, search.md] is 11 to 18 h; I got ~3 files/s under tonight's shared cap [M: 1,500 in 506 s] | Yes, tonight |
| Approval | Publishing needs the owner's yes (plan, job 19 (branch `claude/sweet-sagan-tgmsto`)) | Yes |
| Bugs | See below | Before publishing |
| Memory | 15 GB, shared by 7 agents tonight | Slows it |
| Money | $3.02 per 34 GB pull [Q, search.md]; ~$20 to read ~225 GB [E at $0.09/GB] | No |

- [Q] PR 320 (merged): party lookup 256 s to 1.3 s, parcel page 290 s to 1.2 s. A pull still fails at `bankruptcy_facts`, out of disk with 11 GB free.
- [Q] PR 374 (open): a storage timeout could drop sources from the index, and an export overwrote the shared copy file by file.
- [Q] PR 415 (draft): judgments marked paid stay on the open list, because their events were never loaded.
- [Q] PR 412 (open): 17 of 36 category questions fail on main by filling the disk. PR 380 (open): 5 of 13 large answers were too long to read.
- [Q] PR 330 and PR 351 (drafts) search straight from storage: 48 of 48 lookups, median 0.59 s. The whole country would mean ~225 GB read and ~226 GB stored; uploading needs a yes.
- [Q] Plan: job 18 (export stored tables) is one session, ~5 h. Job 19 (rebuild and publish) is ~8 h, no code, on a machine with well over 60 GB free.

Private builds possible here, fetch time only [E]:

| Private index | Files | At 40 files/s | At tonight's 3/s |
|---|---|---|---|
| Judgments, best 12 sources (861,579; 46%) | 6,800 | 3 min | 38 min |
| Judgments, best 15 (1,071,219; 57%) | 30,000 | 12 min | 2.8 h |
| Judgments, all 64 (~0.7 GB on disk) | 490,000 | 3.4 h | 46 h |
| Indiana, missing sources only | 3,200 | 1 min | 18 min |
| Pennsylvania, missing sources only | 146,000 | 61 min | 13.5 h |
| Ohio, missing sources only | 442,000 | 3.1 h | 41 h |
| Everything missing | 2.0M | 14 h | 7.6 days |

### Inferences

- One state at a time fits the disk: the largest is ~25 GB (New York) [Q, search.md]. Tonight's request cap is what rules it out for most states.
- A judgments-only index gives name lookups, not leads. Leads also need the same counties' owners.

### Gaps

- I did not run a pull or build, as instructed. Times are arithmetic.

## 3. What would the owner ask, and what fails?

### Takeaway

Six of the nine questions below need a link that is missing. Three need a filter or column that one person can add.

### Cited Findings

| Question | Today | What is missing |
|---|---|---|
| Federal judgment to parcel | Same name in the state only, a lead and not proof. The federal file has no address and [cuts names at about 30 characters](../../src/equity/adapters/federal/fjc_idb.py) | Link |
| All debts of a person across counties | Name search. People are merged in Ohio only, and 79% of judgments are not indexed | Index, then link |
| All liens on a parcel, in order | The search exists. Lien order was right in [6 of 49 checked cases](../../config/accuracy_floors.yaml) [Q] | Link |
| Who holds this judgment now | Code exists; its table is not in the shared copy. 49 of 190 finished county builds cite earlier documents [M] | Index, then link |
| A company's officers' homes | Officers are listed with a [nationwide count of same-name parcels](../../src/equity/search.py) | Query, then link |
| Debts in a county, sorted by equity | Lead and judgment searches filter by state, [not county](../../src/equity/mcp_server.py) | Query (small), then link |
| Find by document number, book and page, or lot | Not possible: [those columns are not copied](../../src/equity/search_index.py) into the index | Query (one person) |
| Upcoming sales and the liens behind them | Search exists; its table is not in the shared copy | Index |
| Is this judgment paid? | Paid events are never loaded (PR 415) | Bug |

- [Q] PR 333 ties 363,292 of 430,845 federal judgments to a docket with full names. That is not in search yet.
- [Q] 8,354 of 19,023 recent federal debtors not marked as companies have a one-word name (branch `claude/sweet-sagan-tgmsto`) in the federal file.
- [M] None of the 190 finished county builds stores an address. A parcel link is the only way past "same name" for those documents.

### Inferences

- Federal judgment to parcel is not a good all-hands job on its own. Federal judgments found recorded at a county (branch `claude/sweet-sagan-tgmsto`) so far: 26 in Westchester NY, 0 in Warren OH [Q].

### Gaps

- I read the search code and did not run these questions; no index exists on this machine.

## 4. What splits into many pieces, and what is one person's job?

### Takeaway

County link rules split cleanly, one county per agent. Index and search code does not: 8 open PRs already edit `search_index.py`.

### Cited Findings

| Work | Independent pieces | Needs | Fit for a large team |
|---|---|---|---|
| Legal text to parcel, per county | 128 finished builds, 33.5M documents [M] | Stored files only; the rule and any load need the owner's yes | Best |
| Same-day deed to mortgage, per county | Not counted; PR 339 covers part | Same | Good |
| Golden searches per state | States x questions | Private indexes, and true answers from outside | Weak tonight |
| Saved searches | [47 on main](../../config/searches), 56 on a branch [M] | A current index to test on | Light; not the gap |
| Answer explanations | Largely done in PRs 378, 380, 396 | | No |
| Export, pull, publish, county filter, number lookups | One set of files | One owner; publishing needs a yes | No |

- [M] Open PRs editing each file: `search_index.py` 8, `matching/resolve.py` 11, `docs/search.md` 13, `search.py` 4 (file lists).
- [Q] The method is proven in one county. PR 358 (open, nothing loaded) tied 12,663 of 19,954 Hernando FL mortgages (63.5%) by lot and subdivision, 99.5% right on 1,686 held-out cases. In four other Florida counties the right property was in the list 77% to 93% of the time.
- [Q] PR 339's same-day deed rule was 95.1% to 99.9% right in five places that print the parcel themselves.
- [Q] The project's own rule: reading lot and subdivision out of legal text ["needs an approved rule"](../../docs/definitions.md).

### Inferences

- Tonight's work can end as tested rules and local link files. Loading them waits for the owner.
- It should start from PR 358's branch, which sits on PR 355. PR 339 edits the same writer and has one line to settle.

### Gaps

- The 128 counts a stored parcel roll by folder: 38 county rolls, 90 statewide only. I did not check that each roll prints lots or subdivisions. The links notes should decide the real list.

## 5. Is search blocked mainly by missing links?

### Takeaway

For county records, yes. Indexing the finished county builds would add 73% more documents and only 7% more parcel links. The stale index is the second block, and it is not labor.

### Cited Findings

Inside the shared search [M, 347 sources with documents]:

| Kind | Sources | Documents | Parcel links | Sources with none |
|---|---|---|---|---|
| Recorder and UCC | 18 | 22,630,966 | 22,349,343 | 7 |
| Permits, rentals, licenses | 63 | 19,307,426 | 14,022,324 | 14 |
| Deeds and sales lists | 57 | 18,777,177 | 18,692,904 | 21 |
| Code cases, city fines | 47 | 11,407,960 | 8,218,039 | 14 |
| Tax debts and sales | 102 | 5,065,316 | 3,816,875 | 19 |
| Liens, judgments, foreclosures | 18 | 1,322,858 | 413,921 | 7 |
| Other lists | 42 | 1,813,650 | 845,005 | 15 |
| **All** | **347** | **80,325,353** | **68,358,411** | **97** |

County record builds waiting outside it [M, all 190 finished]:

| Finished builds | Builds | Documents | Parcel links |
|---|---|---|---|
| All | 190 | 58,585,899 | 4,588,930 (at most 7.8%) |
| Recorder indexes with no link in the count file | 153 | 24,411,209 | 250,865 in 31 of them |
| Recorder indexes with links on under 25% | 12 | 23,124,961 | 645,230 |

- [M] The count files miss some links. 31 builds (30 in West Virginia, and Chester PA) hold a separate `deed_links.parquet`: 192,897 of 2,615,000 documents. So 122 recorder builds (21.8M documents) have no link at all, not 153 (uncounted_links.json).
- [M] Legal text is on at least half the sampled documents in 124 of the 153 builds (17.6M documents) and 9 of the 12 (16.4M). 128 of those 133 have a parcel roll stored for the county or state (n = 637,286 sampled documents; legal.out).
- [M] No legal text in the sample: San Mateo CA (870,969 documents) and Stanislaus CA (645,607). Hudson NJ (3,298,962) prints it on 11%.

### Inferences

- Adding the 190 builds takes documents from 80.3M to 138.9M and links from 68.4M to 72.9M. Documents tied to no parcel go from at least 19% to at least 50%.
- Links can be several per document, so linked shares here are the most they can be.

### Gaps

- The legal-text sample is the files agents had already cached, not a random draw. Some builds have few rows (Eagle CO 979, Chelan WA 633).
- How much of the 33.5M documents a lot rule would tie is unknown outside the counties in PRs 339 and 358.
