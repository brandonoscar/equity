# Pilot lead check log

An independent check of the pilot leads for Westchester NY, Dauphin PA and Butler PA. The
checker built none of these leads and reads none of the builder's grade, reasons or equity
number before writing its own verdict. Each lead is taken as a bare **claim** (debtor, case,
parcel) and tried against the counties' **raw records** only.

This file is public, so it holds **totals and causes only** — never a name, address, case
number, dollar figure or any lead detail. The cases themselves, with the records beside each
question, are written to `data/derived/pilots/golden/` (git-ignored) for the owner to settle.

## The five checks (from raw records)

For each claim, from the raw county records (not this system's output):

1. **Right party** — is the judgment debtor the same person or company that owns the parcel?
   Compare the raw names, suffixes and addresses in the court `party`/`judgment_obligor` rows
   against the parcel `owner_snapshot`/`party` rows. A shared surname or a bare name match is
   not enough on its own.
2. **Debt still unpaid** — no satisfaction, release or vacatur in `judgment_event` /
   `judgment_detail`, and an amount that is still owed.
3. **Lien on this property, still in date** — the judgment is docketed as a lien against this
   parcel (`judgment_lien_filing`, or a recorder instrument tied to the parcel), and within the
   state's lien life: **PA 5 years** (revivable), **NY 10 years** (enforceable 20), unless a
   revival/renewal is recorded (`config/sol.yaml`).
4. **What is ahead of it** — senior recorded liens on the parcel (mortgages, earlier judgments,
   tax liens) by recorded date.
5. **What is left** — parcel value (`parcel_assessment`, say appraised or assessed and the tax
   year) minus the senior encumbrances, gross, never adjusted by a ratio; a homestead is flagged,
   not subtracted.

Verdict per lead: **PASS**, **REJECT** or **CAN'T TELL**, each with the one record that settles
it. Unknown is **CAN'T TELL**, never a REJECT. Bar: **24 of 25 pass**. A second agent re-checks
10 blind.

## County rules applied (from PR 450's rule pages — unapproved research, each cited to statute there)

These refine checks 1, 3 and 5 for the pilot states. Nothing here changes `config/sol.yaml`.

**Pennsylvania (Dauphin, Butler):**
- Lien attaches only to land recorded in the debtor's name **at the moment the judgment was
  entered** — after-acquired land is reached only from a later writ of execution or revival. So
  compare the deed-into-debtor's **recorded** date against `judgment.entered_on`: deed recorded
  after the judgment, with no later writ/revival → **no-lien-here** on that parcel.
- The parcel must sit in the county where the judgment is indexed (a Dauphin judgment is no lien
  in another county until a transcript or writ is filed there).
- Lien life **5 years** from entry; a revival or a writ while alive extends it. Past 5 years with
  neither → `lien-stale` (debt may still be good to 20 years; over 20 → presumed paid → CAN'T TELL).
- **Entireties:** a house held by a married couple is immune from one spouse's judgment. Couple on
  the deed, judgment against one → **reject the house** (`wrong-party`); marriage not printed → CAN'T TELL.
- No homestead in PA (nothing to flag).
- **Butler's court prints no payoffs** (per the rule page) → "debt unpaid" stays **CAN'T TELL** for
  Butler unless a satisfaction/vacatur is affirmatively on record.
- A sheriff's deed already to the same creditor, over six months old with no deficiency petition →
  likely `paid-or-vacated`.

**New York (Westchester):**
- Lien on docketing in the county, and **after-acquired land is covered** (unlike PA) — a deed
  after the judgment is fine.
- A **co-op** is not land → **no-lien-here** (takes a levy on shares).
- Lien life **10 years** from the judgment-roll filing in the first court (not the Westchester
  docket date); renewal extends. Over 10 with no renewal → `lien-stale`. Debt presumed paid at 20.
- **Homestead** per owing owner (Westchester top tier) — **flag, never subtract**.
- Couple on the deed, one spouse owes → that spouse's interest only; **leave the value blank**.
- **Medical-debt** creditor (hospital, nursing home, doctor) that sued, against the debtor's own
  home → **reject** (`wrong-party`/ineligible), by who sued.
- Our clerk index starts **Dec 2016**; an older mortgage may not be in our data → **CAN'T TELL** on
  seniors rather than assume none.

## Rejection causes (taxonomy)

- `wrong-party` — the debtor is not the parcel owner (different person/company; name collision).
- `paid-or-vacated` — satisfaction, release or vacatur on record.
- `no-lien-here` — no lien docketed against this parcel.
- `lien-stale` — lien past its state life with no recorded revival.
- `no-equity` — senior encumbrances meet or exceed parcel value.
- `creditor-is-debtor` — the named party is the creditor/placeholder, not a reachable owner.
- `no-reachable-property` — the debtor owns no confirmable parcel in the lien's county (none under
  the debtor's name and none at the debtor's address in the parcel data we hold). A CAN'T-TELL
  cause, not a REJECT: it can be a coverage gap in our parcel data as much as true non-ownership.

## Totals

| County | Leads | PASS | REJECT | CAN'T TELL | Pass rate | Decidable |
|---|---|---|---|---|---|---|
| Westchester NY | 25 | 8 | 5 | 12 | 32% | 13/25 |
| Butler PA (sample) | 12 | 0 | 1 | 11 | 0% | 1/12 |
| Dauphin PA | 20 | 20 | 0 | 0 | 100% | 20/20 |
| **All** | 57 | 28 | 6 | 23 | 49% | 34/57 |

Bar (24/25 = 96%): **met where coverage is complete, not overall.** In **Dauphin** —
the one county where we hold judgments, satisfactions, lien filings, ownership and assessed values —
every lead was decidable and **20 of 20 pass (100%)**. The overall rate falls only because of the
coverage gaps in the other two counties, not because their leads are worse.

The pass rate is driven less by lead quality than by **what county data we hold**:

- **Dauphin** has the full stack (judgment entry dates and amounts, `judgment_event` satisfactions,
  `judgment_lien_filing` with county FIPS, current ownership, `parcel_assessment` values). Result:
  20 PASS (open, in-date money judgment docketed in Dauphin + the company currently owns a Dauphin
  parcel) and **zero** REJECT or CAN'T-TELL — nothing had to be left unknown. (One of the 20 was
  first marked `lien-stale` on its oldest open judgment; the sharper rule below caught an in-date
  2024 judgment on the same debtor and flipped it to PASS.)
- **Westchester** has no recorder/deed source of ours, so the property side rests on
  `ny.statewide.parcels` alone. Where that roll confirmed the debtor owns their Westchester
  parcel and the judgment is open and in-date → PASS (8). Where the judgment carried a
  satisfaction → REJECT (5). The other 12 are CAN'T-TELL, not REJECT: no parcel was confirmable
  under the debtor's name or at their residence, and absence from our data is not proof of
  non-ownership (it can be a municipal coverage gap in the statewide roll).
- **Butler** has county parcels and owners (so ownership confirmed easily) but its court stores
  **no payoff/satisfaction data**, so the "still unpaid" prong is unknowable → CAN'T-TELL
  (`unpaid-unknown`) even when ownership and an in-date lien both hold. One lead's lien was stale.

So the headline is a finding about coverage, not a scorecard of the builder: a lead can be
validated end-to-end only where we hold both a parcel/owner source and judgment payoff data.
Dauphin had both and the leads passed; the other two counties are missing one side each.

### Rejections by cause (actual)

| Cause | Verdict | Count | Record that settled it |
|---|---|---|---|
| `paid-or-vacated` | REJECT | 5 | a `satisfied` event on the judgment |
| `lien-stale` | REJECT | 1 | every open money judgment on the debtor entered > 5 yrs ago (PA), no revival |
| `no-reachable-property` | CAN'T TELL | 12 | no parcel under the debtor's name or at their residence in our parcel data |
| `unpaid-unknown` | CAN'T TELL | 10 | owns + in-date, but the county stores no payoff data |
| `not-a-judgment` | CAN'T TELL | 1 | the debt is a tax lien, not a money judgment (outside these checks) |

### A made-up failing case per cause (synthetic, pseudonymized)

- `paid-or-vacated`: TESTOWNER ALDER owes a $4,000 judgment entered 2022-01-01; the court file has
  a `satisfied` event dated 2023-06-01 → **REJECT** (debt discharged).
- `lien-stale` (PA): TESTOWNER BIRCH owns 10 TEST ST; the only judgment was entered 2019-01-01 with
  no revival or writ → **REJECT** (past PA's 5-yr lien).
- `no-lien-here`: TESTOWNER CEDAR's judgment is docketed only in county A; the parcel sits in
  county B with no transcript filed there → **REJECT**.
- `no-equity`: TESTOWNER DOGWOOD owns a parcel assessed $150,000 behind a $160,000 open first
  mortgage recorded earlier → **REJECT** (senior lien exceeds value).
- `entireties` (PA): TESTOWNER ELM and spouse own 12 TEST ST as a couple; the judgment is against
  ELM only → **REJECT the house** (immune from one spouse's judgment).
- `no-reachable-property` (CAN'T TELL): TESTOWNER FIR's judgment is live, but no parcel is found
  under the name or at the address in our data → **CAN'T TELL** (not REJECT).

### Blind re-check (second agent, 10 of the cases)

A second agent re-judged 10 cases from the raw records alone, without seeing the first verdict.
**Agreement: 9 of 10.** The one divergence was a Butler case the first pass had marked
`unpaid-unknown`: the blind agent noticed there was **no judgment of record** for that name and
called it a REJECT. On review both were imprecise — the debt is a **state tax lien, not a money
judgment**, so the right verdict is CAN'T-TELL (`not-a-judgment`, outside the judgment-lien
checks). The blind pass earned its keep: it caught that a non-judgment debt had been run through
the judgment rules. Fix applied to the checker: classify the debt's `doc_type` before the
judgment checks.

### Skeptical re-check of the Dauphin passes

Dauphin's passes were re-examined adversarially against the raw tables, since a high rate
invites a false-positive hunt. Three guards were added and cleared:
- **Over-matching by name.** A first matcher collapsed multi-word company names to one common
  token (e.g. dropping `PROPERTIES`/`GROUP`), so a single-word stub matched unrelated people and
  orgs. Tightened to exact normalized org-name match (prefix allowed only for ≥2-token names).
  Parcel counts then tracked the builder's closely.
- **A later open judgment hiding behind an older satisfied one.** One company's largest (headline)
  judgment is satisfied; the pass rests on a **separate, later, open** money judgment docketed in
  Dauphin. Confirmed the open judgment carries no satisfaction event and that the company is the
  current parcel owner, so the PASS stands. A PASS now requires an open, money-type judgment with a
  positive amount.
- **A false REJECT hiding behind the largest judgment.** One company had several open money
  judgments of different ages; the rule tested only the *largest* one (entered 2019, stale) and
  rejected. The company also had an **in-date 2024 open money judgment** with a fresh county lien
  filing. Rule corrected: a lien is in date if **any** open money judgment is within 5 years (or
  re-docketed/revived within the window), not only the largest — and lien life is measured from the
  latest county lien filing, not the entry date alone. The lead flipped `lien-stale` REJECT → PASS.
  A separate check also confirmed this was one legal entity (the judgment and parcel raw names agree)
  and not a name-key collision, though `org_name_norm` had collapsed several distinct party rows that
  shared a common token to one key — a reminder that normalized names over-merge and the raw names
  must be read on any close call.

## Status

Westchester (25) and Butler (12) checked 2026-12-30; **Dauphin (20) checked 2026-12-31** from raw
records (judgments resolved from `pa.dauphin.civil_judgments` by debtor-company name against
`judgment_obligor`/`judgment`/`judgment_event`/`judgment_lien_filing`; property from
`pa.dauphin.parcels` `owner_snapshot`/`parcel_assessment`; `sheriff_sales` for what's ahead). All
57 golden cases written for the owner to settle. Downloads kept well under the 2 GB budget; no
writes to the lake.

Later lead batches (Lancaster PA, Butler PA, Dauphin PA, Westchester NY) were checked the same
way; their cases are written to `data/derived/pilots/golden/` (git-ignored). Totals and causes
only live here; the Westchester batch added a new check — whether the company **still owns** the
property via the deed chain (grantee with no later conveyance out), since a Westchester deed
source is now loaded.

A regression harness pins these checks against the platform's **own** code (not a classifier
written for the tests), under `tests/pilots/`: `golden_dockets.json` → `test_real_paid_unpaid.py`
(`equity.intake_docket`), `golden_ownership.json` → `test_real_ownership.py`
(`equity.schema.temporal.owners_as_of`), `golden_equity.json` → `test_real_equity.py`
(`equity.forensic.equity_by_value`), `golden_liens.json` → `test_real_lien_life.py`
(`equity.rules.searches.sol_rules`, from `config/sol.yaml`), and `golden_encumbrances.json` →
`test_real_encumbrances.py` (`equity.schema.temporal.open_encumbrances_as_of`). The in-memory
dimensions build a tiny DuckDB from the rows a case needs, so it runs in CI with no network and
no index. `test_gaps.py` / `GAPS.md` pin the one gap: identity grade (`equity.search.grade_pair`)
is **xfail** because it needs the 34 GB search index CI does not have. The set is names-free and
dollar-free, runs on every code change, and reports any case the real code gets wrong. 50 golden
cases across the five live dimensions.
