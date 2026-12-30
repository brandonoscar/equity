# Pilot lead check log

An independent check of the pilot leads for Westchester NY, Dauphin PA and Butler PA. The
checker built none of these leads and reads none of the builder's grade, reasons or equity
number before writing its own verdict. Each lead is taken as a bare **claim** (debtor, case,
parcel) and tried against the counties' **raw records** only.

This file is public, so it holds **totals and causes only** — never a name, address, case
number or any lead detail. The cases themselves, with the records beside each question, are
written to `data/derived/pilots/golden/` (git-ignored) for the owner to settle.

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
- **Homestead $204,825 per owing owner** (Westchester top tier) — **flag, never subtract**.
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

| County | Leads | PASS | REJECT | CAN'T TELL | Pass rate |
|---|---|---|---|---|---|
| Westchester NY | 25 | 8 | 5 | 12 | 32% |
| Butler PA (sample) | 12 | 0 | 1 | 11 | 0% |
| Dauphin PA | not reached | — | — | — | — |
| **All so far** | 37 | 8 | 6 | 23 | 22% |

Bar (24/25 = 96%): **not met** on an independent raw-record check.

The pass rate is driven less by lead quality than by **what county data we hold**:

- **Westchester** has no recorder/deed source of ours, so the property side rests on
  `ny.statewide.parcels` alone. Where that roll confirmed the debtor owns their Westchester
  parcel and the judgment is open and in-date → PASS (8). Where the judgment carried a
  satisfaction → REJECT (5). The other 12 are CAN'T-TELL, not REJECT: no parcel was confirmable
  under the debtor's name or at their residence, and absence from our data is not proof of
  non-ownership (it can be a municipal coverage gap in the statewide roll).
- **Butler** has county parcels and owners (so ownership confirmed easily) but its court stores
  **no payoff/satisfaction data**, so the "still unpaid" prong is unknowable → CAN'T-TELL
  (`unpaid-unknown`) even when ownership and an in-date lien both hold. One lead's lien was stale.
- **Dauphin** (20 leads) was not reached within the download budget / session window; it has both
  parcels and satisfaction data and should verify cleanest of the three.

So the headline is a finding about coverage, not a scorecard of the builder: a lead can be
validated end-to-end only where we hold both a parcel/owner source and judgment payoff data. Only
Westchester had payoff data here, and only for the towns the statewide roll covers.

### Rejections by cause (actual)

| Cause | Verdict | Count | Record that settled it |
|---|---|---|---|
| `paid-or-vacated` | REJECT | 5 | a `satisfied` event on the judgment |
| `lien-stale` | REJECT | 1 | newest judgment entered > 5 yrs ago (PA), no revival |
| `no-reachable-property` | CAN'T TELL | 12 | no parcel under the debtor's name or at their residence in our parcel data |
| `unpaid-unknown` | CAN'T TELL | 11 | owns + in-date, but the county stores no payoff data |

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

## Status

Westchester (25) checked 2026-12-30 from raw records (judgments resolved from
`ny.westchester.civil_judgments`; property from `ny.statewide.parcels`, matched by owner name and
by residence address). Dauphin (20) and Butler (self-contained DuckDB) queued. Golden cases and the
blind re-check follow. Downloads kept well under budget; no writes to the lake.
