# Collisions and limits: what is taken tonight, and what a big parallel build would hit

Counted 23:28 to 23:44 UTC on 2026-12-28. "Measured" was counted here, "quoted" comes from a PR or doc, "estimated" was worked out and the method is given.

## What is being changed now, and which candidate tasks collide?

### Takeaway
Four of the eight candidates (c, d, f, h) are already being done by another session, and three (b, e, g) partly overlap. Only (a), tying documents to parcels by legal description outside Florida, is free. It has three conditions: the owner approves the rule, the county already has some tied documents, and each county passes a quick test before anyone spends time on it.

### Cited Findings

| Candidate | Who holds it | Verdict |
|---|---|---|
| (a) Legal description to parcel | Six Florida counties in PR 358; deeds and same-day mortgages in PR 339 | Free outside Florida |
| (b) Raw fields nobody reads | Names in PR 384 and PR 390; liens in PR 403 | Partly free |
| (c) Printed references between documents | PR 331, PR 354, PR 397, PR 394, PR 399, PR 402 | Taken |
| (d) Unread codes under OTHER | PR 369: 1,957 codes in 232 counties, pushed again at 23:20; PR 375 | Taken |
| (e) Hand-checked answer keys | 300 matches checked today on one branch (branch `claude/match-checks-2026-12-28`); planted cases in PR 393 | Partly free; best as the checking step of (a) |
| (f) Federal records to property | PR 333, which has merge conflicts and waits for the owner to read it | Taken, and thin |
| (g) Company owner to registry | PR 390, PR 384 | Partly free |
| (h) One index per state | PR 374, PR 396, PR 412, PR 415; a session is working on search now | Taken |

- 67 PRs are open (measured 23:41). The first 66 by topic: paid debts, lien order and equity 15; weekly match 13; loader and lost data 10; search 7; new sources 5; site pauses 4; documents to parcels 3; names and companies 3; document types 2; mentions table 2; federal 1; faster tests 1.
- The project's definitions say reading lots out of legal text "is legal-description matching, which needs an approved rule". [docs/definitions.md](../../docs/definitions.md)
- #358 must not merge without the owner's yes, and #355 merges first (quoted). PR 358
- #358's reader needs the parcel number to contain the lot, and some of the county's documents already tied to parcels, which teach it the subdivision names (quoted). config/parcel_lots.yaml (branch `claude/legal-lots-1798433737`)
- The `parcel` table has no legal text column, so the two texts cannot simply be compared (measured). [V0003](../../src/equity/schema/migrations/V0003__property.sql)
- Of seven counties tried, one (Hernando) was tied outright: 12,663 of 19,954 mortgages, 99.5% right. In the five Florida counties tested by lot alone, the lot left one property for 8.8% to 63.9% of mortgages, and that property was right 90% to 99% of the time, on small samples in four of them. Hamilton OH failed at 3.4% (quoted). docs/mortgage_search.md (branch `claude/legal-lots-1798433737`)
- 43 recorder sources on main already tie deeds to parcels by book and page: West Virginia 30, North Carolina 6, Florida 4, and one each in Mississippi, New York and Pennsylvania (measured). [config/deed_links.yaml](../../config/deed_links.yaml)
- Spokane WA, Lubbock TX and Lucas OH print legal text on 96-100% of deeds and mortgages but have no tied documents (quoted, 8 files each). From the shared research brief.
- Federal judgments recorded at a county: 26 in Westchester NY, 0 in Warren OH (quoted). docs/federal_keys.md (branch `claude/sweet-sagan-tgmsto`)

### Inferences
- (a) is a chain per county: tie deeds, learn the subdivision names, then tie mortgages. The 39 sources outside Florida that already tie deeds are the natural first wave. Places like Spokane need the deed step first.
- (f) stays small however many agents work on it, because counties record few federal judgments.

### Gaps
- Not checked: in which of those 39 counties the parcel number contains the lot. That decides how far (a) can go, so test it first.
- Work other sessions have not pushed is known only from their status lines.

## Which files would 50 to 150 agents all edit, and can it be one file per county?

### Takeaway
For (a), yes: one settings file per county, one new program file and one test that reads the folder, with no file any open PR is editing. For (c), (d), (f) and (h), no. For (b), at most one agent per website platform.

### Cited Findings

| File | Open PRs editing it (of 66, measured) | Needed by |
|---|---|---|
| `docs/search.md` | 13 | h |
| `src/equity/matching/resolve.py` | 11 | e, g |
| `tests/test_resolve.py` | 10 | e, g |
| `tests/test_search_index.py` | 9 | c, h |
| `src/equity/search_index.py` | 8 | h, and (a) once shown in search |
| `docs/coverage_by_county.md`, `docs/gaps.md`, `docs/definitions.md` | 8, 7, 7 | any task that updates the docs |
| `src/equity/forensic.py` | 7 | c |
| `src/equity/matching/equity.py`, `src/equity/adapters/liens.py`, `config/debt_kinds.yaml` | 6 each | c; b; b |

- The table counts files listed on each open PR. 82 of the 1,713 files touched are in two or more PRs.
- #358 keeps all its counties in one file. Copying that design would put every agent in the same file. PR 358
- #369 keeps every code in one generated file of 11,507 lines (measured). PR 369
- `legal_desc_rule` is already an allowed way to tie a document, so (a) needs no database change. [V0004](../../src/equity/schema/migrations/V0004__instruments.sql)
- 327 recorder settings files share about 42 website platforms; the four biggest cover 191 (measured). [config/recorders](../../config/recorders)
- New code in `src/equity/matching/` must be 95% covered by tests. [ci/coverage_floors.toml](../../ci/coverage_floors.toml)

### Inferences
- Layout for (a): `config/lot_rules/<recorder source>.yaml`, one per county; one new program file outside `matching/`; one test that walks the folder. Leave search, definitions and generated pages alone and list those lines in the PR.
- Agents write only their own file and return counts. One agent commits.
- If it uses #358's reader it must wait for #355 and #358. A new program file can start from main now.
- Answer keys hold real names, so only counts can go in the public repo. The keys vanish with the machine unless the owner names a private place for them.

### Gaps
- Not tested: whether #358's reader works for a new county from settings alone.

## What must wait for the owner, what needs no yes, and would a big PR join the pile?

### Takeaway
A tested branch with measured accuracy can be finished tonight without a yes. The matching rule, merging, uploading and publishing an index all need the owner, so nothing built tonight reaches search by 05:00 UTC.

### Cited Findings
- 64 PRs merged in the last 7 days, 27 of them today. The median wait was 8.9 hours; a quarter waited more than 19 (measured).
- 46 PRs were opened between 17:57 and 22:00 UTC today, and 4 had merged by 23:32 (measured).
- Test runs: 42 queued at 23:41; 5 running and 11 held at 23:36; 15 finished in the 3 hours to 23:28 (measured).
- "A branch without a pull request runs nothing here: use `make check`, or open one." Each push to an open PR cancels its older run. [ci.yml](../../.github/workflows/ci.yml)
- Owner review is required for `tests/golden/`, `ci/`, `.github/`, `Makefile`, `pyproject.toml`, `config/sol.yaml`, `config/rules.yaml` and `config/doc_types.yaml`. [CODEOWNERS](../../.github/CODEOWNERS)
- The last test run to finish on main was created at 09:22 UTC; 17 of the 19 after it were cancelled (measured 23:35).
- The shared search index is dated Nov 28 and holds none of the county recorder indexes (quoted). From the shared research brief.

### Inferences
- A PR opened now would join the pile and wait about 10 hours for its first test result: 53 runs ahead at 5 an hour (estimated).
- To avoid that, push a branch with no PR, run `make check` once at the end (keep 45 minutes for it), then open one PR from main, switched off, with an accuracy table per county.
- A new branch may inherit failures from main that it did not cause.

### Gaps
- GitHub had not worked out whether 25 of the open PRs merge cleanly.

## What are the real limits, and would separate cloud sessions help?

### Takeaway
The wall is reading small files under the shared limit of four downloads at a time. CPU, memory, money and agent count are not the problem. Separate cloud sessions add agents, but they share the storage and the test queue.

### Cited Findings

| Limit | Number | Basis |
|---|---|---|
| Agents at once | 8 per workflow on this machine, 1,000 per workflow in all | quoted, workflow tool reference |
| CPU, memory, disk | 4 CPUs, 16 GB, 60 GB free; load 0.3-0.7 with 7 agents | measured |
| Download speed under the limit | about 7 files a second at best | measured |
| One small file | 0.2 to 1.3 s once a slot is free; waits up to 16 s | measured, n=8 |
| Files per county, documents table | median 759, mean 1,729 | measured, n=112, not a random sample |
| Files per county, three tables | median 7,419 | measured, n=13 |

- Storage has served 30 to 50 files a second, so the four-at-a-time limit is the brake. A full index would be about 145 GB, more than this disk holds (both quoted). [docs/search.md](../../docs/search.md)
- Storage returned HTTP 500 when hit hard (quoted). None were logged in tonight's first 1,712 downloads (measured). From the shared research brief.
- Each cloud session gets its own 4 vCPUs, 16 GB of memory and 30 GB of disk. [Claude Code docs](https://code.claude.com/docs/en/cloud-environments)
- Downloads beyond the plan's 250 GB cost $0.09 a GB. [Supabase](https://supabase.com/docs/guides/platform/manage-your-usage/egress)

### Inferences
- In 4.5 working hours the limit allows about 113,000 files (estimated): 15 counties read in full across three tables, or 180-file samples from about 600. So test on samples and read in full only the counties that pass.
- The download limit is kept per machine. Several machines must first agree on a shared total, because live loads use the same storage.

### Gaps
- Unknown: this month's download total, and how many downloads at once are safe.

## What did earlier large efforts yield, as a guide to 5 hours?

### Takeaway
Writing settings files is fast and checking them is slow. The one comparable job took about 30 minutes a county with measured accuracy, and tied mortgages outright in one county of seven.

### Cited Findings
- 3,522 new source settings files were added across all branches since Dec 22, 1,246 of them in one hour on Dec 23 (measured).
- One session took six Florida counties to measured results between 04:16 and 07:31 UTC today (measured from commit times). PR 358
- Today's hand check found 140 of 140 top-grade matches right, and 76 of 160 second-grade ones (quoted). Match check (branch `claude/match-checks-2026-12-28`)
- Very large PRs stall: PR 351 (634 files) and PR 376 (246 files) are still open (measured).

### Inferences
- Labor alone would cover 55 to 85 counties on one machine tonight, not 150: 8 agents for 4.5 hours at 25 to 40 minutes a county.
- At #358's rate, the 39 counties that already have tied deeds would give 5 or 6 tied outright. The others would get a shorter list of possible properties. This is a rough guess from seven counties, six of them picked because the parcel number holds the lot.

### Gaps
- No other past job had both a county count and a measured accuracy, so there is nothing to check these rates against.
