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

## Rejection causes (taxonomy)

- `wrong-party` — the debtor is not the parcel owner (different person/company; name collision).
- `paid-or-vacated` — satisfaction, release or vacatur on record.
- `no-lien-here` — no lien docketed against this parcel.
- `lien-stale` — lien past its state life with no recorded revival.
- `no-equity` — senior encumbrances meet or exceed parcel value.
- `creditor-is-debtor` — the named party is the creditor/placeholder, not a reachable owner.

## Totals

| County | Leads | PASS | REJECT | CAN'T TELL | Pass rate |
|---|---|---|---|---|---|
| Westchester NY | — | — | — | — | — |
| Dauphin PA | — | — | — | — | — |
| Butler PA | — | — | — | — | — |
| **All** | — | — | — | — | — |

Bar (24/25): _pending_.

### Rejections by cause

| Cause | Count | Illustrative failing case (made up) |
|---|---|---|
| _pending_ | | |

### Blind re-check (second agent, 10 of 25)

Agreement: _pending_.

## Status

Leads not yet published to `derived/pilots/{westchester,dauphin,butler}` at first check
(2026-12-30). Formats studied from the counties' raw lake records; checker and golden-case
scaffolding ready. Verdicts fill in as the leads arrive.
