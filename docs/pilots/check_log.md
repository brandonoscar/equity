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
| Dauphin PA | — | — | — | — | — |
| Butler PA | — | — | — | — | — |
| **All so far** | 25 | 8 | 5 | 12 | 32% |

Bar (24/25 = 96%): **not met by Westchester** on an independent raw-record check (8 of 25 confirmed).

The dominant reason is not a wrong verdict but a **data limitation**: for a Westchester lead the
property side rests on `ny.statewide.parcels` alone (we hold no Westchester recorder/deed source),
and that roll confirmed ownership for only some towns. Where it did confirm the debtor owns their
parcel and the judgment is open and in-date, the lead PASSed (8). Where a satisfaction was on the
judgment, it was REJECTed (5). The remaining 12 are CAN'T-TELL, not REJECT, because absence of a
parcel in our data is not proof of non-ownership.

### Rejections by cause

| Cause | Count | Notes |
|---|---|---|
| `paid-or-vacated` | 5 | satisfaction event on the judgment (all small, $0.4k–$18k) |
| `no-reachable-property` (CAN'T TELL, not REJECT) | 12 | no parcel under name or at residence in our NY parcel data |

### Blind re-check (second agent, 10 of 25)

Agreement: _pending_.

## Status

Westchester (25) checked 2026-12-30 from raw records (judgments resolved from
`ny.westchester.civil_judgments`; property from `ny.statewide.parcels`, matched by owner name and
by residence address). Dauphin (20) and Butler (self-contained DuckDB) queued. Golden cases and the
blind re-check follow. Downloads kept well under budget; no writes to the lake.
