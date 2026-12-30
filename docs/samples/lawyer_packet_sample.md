# Claim package: oh.testcounty.liens:i1

As of 2026-01-15. Records in the index only; see 6 for what they do not show. Each line ends with the date its source was last read.

## Data dates

- WARNING: debt source oh.testcounty.liens was last read 2025-11-01 (75 days before 2026-01-15, over 30): a release, satisfaction or assignment recorded since would not show; re-read it before acting

| Source | Last read | How the date is known |
|---|---|---|
| oh.testcounty.liens | 2025-11-01 | fetched |
| oh.testcounty.parcels | 2026-12-27 | indexed |

## 1. What is owned

- JUDGMENT_LIEN (None), dated 2024-01-15, $25,000 (the amount the source states as owed at its last extract), `oh.testcounty.liens:i1` [read 2025-11-01]

## 2. Who enforces it

- Creditor of record: TESTOWNER CREDIT LLC (unknown), `oh.testcounty.liens:i1` [read 2025-11-01]
- Assignment `oh.testcounty.liens:a9` 2025-02-01: TESTOWNER OTHER FUND to TESTOWNER BUYER LLC [read 2025-11-01]

Chain of assignments (1 gaps; recorded assignments in the loaded records only; an unrecorded assignment would not appear):
1. `oh.testcounty.liens:i1`  creditor of record: holder TESTOWNER CREDIT LLC [read 2025-11-01]
2. `oh.testcounty.liens:a9` 2025-02-01 assignment from TESTOWNER OTHER FUND: holder TESTOWNER BUYER LLC [read 2025-11-01]
- Gap: `oh.testcounty.liens:a9` 2025-02-01: the assignor (TESTOWNER OTHER FUND) is not the holder before it (TESTOWNER CREDIT LLC); an assignment between them is not loaded [read 2025-11-01]

## 3. Against whom

- TESTOWNER ALPHA SMITH (debtor, `oh.testcounty.liens:d1`) [read 2025-11-01]
- Identity grade A (lien_names_parcel); 2 records with this name in the state, `oh.testcounty.liens:d1` [read 2025-11-01]

## 4. What could defeat it

- No release or satisfaction recorded in the loaded records, `oh.testcounty.liens:i1` [read 2025-11-01]
- Enforce until 2029-01-15, lien until unknown (ORC 2329.07, 2325.18 (dormancy, revival); 2329.02 (certificate of judgment)), `oh.testcounty.liens:i1` [read 2025-11-01]
- Bankruptcy: matcher None, same-name cases 0; check unknown: no bankruptcy case found with this name, but the state's courts are not all checked (no history loaded for ohnb, ohsb), `oh.testcounty.liens:d1` [read 2025-11-01]
- Homestead on the parcel None, owner-occupied True, `oh.testcounty.liens:d1` [read 2025-11-01]
- Deeds after the debt 0 (last None); deceased flag False; action gate None, `oh.testcounty.liens:d1` [read 2025-11-01]
- service of process: not checked (no docket loaded), `oh.testcounty.liens:i1` [read 2025-11-01]

Statutes behind the rules (approved means confirmed by the owner; nothing unapproved is applied):

| Rule | Statute | Approved | Used | File |
|---|---|---|---|---|
| enforcement and lien clock | ORC 2329.07, 2325.18 (dormancy, revival); 2329.02 (certificate of judgment) | yes, Brandon: accepted unverified research (config/sol_proposed.yaml, 2026-11-23) on 2026-11-28; check against the statute | yes: the clock dates in 4 come from it | config/sol.yaml |
| homestead exemption | ORC § 2329.66(A)(1) | no | no: flagged, never subtracted | config/exemptions_proposed.yaml |

- 16 more drafted rules for the state, none approved or applied, are listed with their citations in the package's JSON (4_what_defeats.statutes), `oh.testcounty.liens:i1` [read 2025-11-01]

## 5. Evidence

- `39001-0001` [read on or before 2026-12-27 (indexed)]
- `oh.testcounty.liens:a9` [read 2025-11-01]
- `oh.testcounty.liens:c1` [read 2025-11-01]
- `oh.testcounty.liens:d1` [read 2025-11-01]
- `oh.testcounty.liens:i1` [read 2025-11-01]
- `oh.testcounty.liens:i2` [read 2025-11-01]
- `oh.testcounty.liens:i3` [read 2025-11-01]
- `oh.testcounty.liens:i4` [read 2025-11-01]
- `oh.testcounty.liens:i5` [read 2025-11-01]
- `oh.testcounty.liens:i6` [read 2025-11-01]
- `oh.testcounty.liens:m1` [read 2025-11-01]
- `oh.testcounty.liens:m2` [read 2025-11-01]
- `oh.testcounty.parcels:o1` [read on or before 2026-12-27 (indexed)]

## 6. First step: what the records do not show

- lien length for OH not confirmed (config/sol.yaml lien_years)
- homestead exemption is proposed research, not verified
- action gate (licensing, identifiers) not run
- bankruptcy check by the matcher not run (same-name count only)
- payment or vacatur after the source's last extract (re-pull before acting)
- no bankruptcy case found with this name, but the state's courts are not all checked (no history loaded for ohnb, ohsb)
- the documents themselves (images) are not in the index: pull the judgment, any assignment and the abstract before acting
- service of process: not checked (no docket loaded)
- chain of assignments: `oh.testcounty.liens:a9` 2025-02-01: the assignor (TESTOWNER OTHER FUND) is not the holder before it (TESTOWNER CREDIT LLC); an assignment between them is not loaded [read 2025-11-01]

## 7. Net

| Parcel | Value | Basis | Year | Senior | Equity behind lien | Recoverable | Data |
|---|---|---|---|---|---|---|---|
| 39001-0001 | $200,000 | appraised | 2025 | $50,000 | $150,000 | $25,000 | read on or before 2026-12-27 (indexed) |

- Collect grade C (DRAFT search setting (config/collect_grade.yaml), not a score), `oh.testcounty.liens:i1` [read 2025-11-01]
- payoff: not calculated (no court judgment is loaded for this claim, and a recording date is not the entry date interest runs from), `oh.testcounty.liens:i1` [read 2025-11-01]

Stack on 2026-01-15 (`39001-0001`, rule below): value $200,000 appraised (tax year 2025); 2 mortgages open, $60,000 stated; rank 2, equity behind the lien $150,000. [read on or before 2026-12-27 (indexed)]

As-of rule: valid time is the recording date: a document counts on the date when it was recorded on or before it (same day included: the index has no time of day), and a lien is released on the date only when a release or satisfaction pointing at it was recorded on or before it. The index keeps no transaction-time history of documents (when a row was loaded or corrected), so this is today's records cut to the date, not what the records showed on the date: a document recorded by then but loaded later is counted.

## 8. Alternatives

- Judgment `oh.testcounty.liens:i4` 2024-02-01 unknown [read 2025-11-01]
- Judgment `oh.testcounty.liens:i6` 2024-02-03 $5,000 [read 2025-11-01]
- Judgment `oh.testcounty.liens:i3` 2024-03-01 $7,000 [read 2025-11-01]
- Parcels owned by the debtor's name: 2, `oh.testcounty.liens:d1` [read 2025-11-01]

Assets by obligor name (same name_key in the state as an obligor (lead, not identity)): 2 parcels, $300,000 value known, $140,000 equity known (1 parcels equity unknown), `oh.testcounty.liens:d1` [read 2025-11-01]

## Documents to order

- [ ] certified copy of the judgment as recorded for `oh.testcounty.liens:i1`: the index holds the index entry, not the document [read 2025-11-01]
- [ ] abstract or transcript of judgment, if one was filed for `oh.testcounty.liens:i1`: the lien's reach and dates as the document gives them [read 2025-11-01]
- [ ] recorded assignment for `oh.testcounty.liens:a9`: the assignment's own terms and signatures [read 2025-11-01]
- [ ] any unrecorded assignment from the seller for `oh.testcounty.liens:i1`: the chain of assignments has a gap (2) [read 2025-11-01]
- [ ] the court case file behind the lien for `oh.testcounty.liens:i1`: the case is not loaded [read 2025-11-01]
- [ ] proof of service (return of service) for `oh.testcounty.liens:i1`: service of process is not checked [read 2025-11-01]
- [ ] title search or owner's report for `39001-0001`: liens and mortgages not in the index [read on or before 2026-12-27 (indexed)]

## File note

- Holder:
- Obligors:
- Collateral and priority:
- Open explanations (from 6):
- Next request:
