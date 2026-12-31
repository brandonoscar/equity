# PA company-owned-property lead pilots (Dauphin, Butler)

A pilot that finds **companies** that both owe an open money judgment and own reachable real
property in one county, with a source for every fact. Deterministic: no AI, no invented score.
Every input is a stored lake row; the lead sets and hand-check samples live under
`data/derived/pilots/<county>/` (git-ignored; shared via `lake_sync push-dir derived/pilots/...`)
and name only companies — no natural persons. This file and the test hold no names.

## What a lead is

A company (party classified `org` at load, `equity.matching.orgs`; a natural person is
*can't tell* and never a lead) that is **both**:

1. a **judgment debtor** of the county with an **open money judgment of $30,000 or more**, and
2. the **confirmed current owner** of at least one county parcel.

**Open money judgment** = `judgment_type = 'money'`, no `judgment_event` of `satisfied`, and **no**
`judgment_disposition_unmapped` flag of any kind. The source's unmapped disposition words
(Settled, Withdrawn, Discontinued, Dissolved, and the rest) are treated as *can't tell* — never
counted as unpaid. Tax and municipal/commonwealth/federal-lien judgments (`judgment_type = 'other'`)
are kept apart and never mixed into the money count.

**Debtor side only.** An obligor row counts only where the party is *not* the judgment's
`claim_holder` (original creditor), *not* a `creditor`/`plaintiff` on the case, and *not* a
`GARNISHEE` (banks named because they hold the real debtor's accounts). Government bodies (the
sanctioned public-obligor pattern, `config/derived_facts.yaml`: CITY/COUNTY/STATE OF …, UNITED
STATES OF AMERICA, …), FDIC mega-creditors (`config/big_creditors.json`) and other banks/credit
unions are dropped — CLAUDE.md "reject the creditor itself". This removes the large class of
foreclosure/tax co-defendants that a raw obligor join carries.

**Confirmed current owner** of a parcel: the parcel's **latest recorded deed still names the
company as grantee** (so there is no later deed out), a recorded **deed (grantee) or mortgage
(borrower) ties that same company** to the parcel, and the **owner list's current owner is the
same company** (exact `org_name_norm`). The recorder UPI joins the owner list by dropping the unit
suffix (`42043-NN-NNN-NNN-000-0000` → `42043-NN-NNN-NNN`); a non-zero unit ending is a unit inside
a parcel and is left alone (the county reading guide, `config/county_guides/pa.*.recorder_index.yaml`).

Values are the county's **assessed** land+building (Tax Assessment), **not market**; no total is
computed beyond the sum. A homestead flag is shown, never subtracted (and Dauphin publishes none).

## Dauphin County (FIPS 42043)

Sources: `pa.dauphin.civil_judgments`, `pa.dauphin.recorder_index`, `pa.dauphin.parcels`
(owner list as of 2026-12-01). The recorder guide's `stored_number` tie is scored `links`.

Counts match storage: **84,879 judgments** (money 68,244 / other 16,635), **341,319 recorder
instruments**, 114,393 parcels / 114,278 owner rows.

Step counts — **genuine company open-money judgments ≥ $30,000**, by judgment and by case:

| Age (entered_on) | Judgments | Cases | Companies |
|---|--:|--:|--:|
| under 5 years | 482 | 293 | 259 |
| over 5 years | 631 | 310 | 275 |
| **all** | **1,113** | **601** | **510** |

(A raw obligor join gives 1,505 / 725 / 603; removing creditor/claim-holder/garnishee and
government/bank parties accounts for the difference.) Tax/lien `other` judgments ≥ $30k, kept
apart: 225 judgments / 204 cases / 120 companies.

Confirmed company-owned parcels: **7,151** across 4,025 companies. Companies that are both a
≥ $30k open-money debtor and a confirmed owner: **20 leads** (ranked by assessed value of owned
parcels in `data/derived/pilots/dauphin/leads.jsonl`, each fact cited by `judgment_uid`,
`case_number`, `parcel_uid`, deed `instrument_uid`, `source_id`). By-judgment totals can
double-count a debt revived or re-entered; the by-case count collapses those.

### Second check by hand (Dauphin)

- **50 parcel ties** (recorder document → parcel), drawn at random: **50 of 50 right** — each
  sampled deed's stored number resolves to a real owner-list parcel. (Some show a later grantee
  than the current owner; that is a sale after the deed, not a wrong tie.)
- **100 ownership ties** (company → parcel): **100 of 100 right** — the parcel's latest deed names
  the company and an acquiring deed/mortgage ties it.
- The 20 lead names were read across the judgment, owner and deed sides: all are the same real
  company (consistent LLC/INC/LP forms), no name collisions.

Bars (the county-guide standard, docs/county_guides.md): parcel ties ≥ 49/50, ownership ties
≥ 95/100 — both met.

## Butler County (FIPS 42019)

Sources: `pa.butler.civil_judgments`, `pa.butler.recorder_index`, `pa.butler.parcels`
(owner list as of **2023-04-10**), `pa.butler.sheriff_sales`, `pa.butler.last_sale`.

Storage: **27,799 judgments** (all typed `money`), 21,281 cases, 96,513 parcels / 95,429 owner rows.

Butler differs from Dauphin, and the build handles each difference:

- The court has **no satisfaction records** (no `judgment_event` table): a money judgment's open
  status is *presumed*, never confirmed paid. 704 explicit unmapped dispositions are still
  can't-tell. Stated on every Butler lead.
- Butler types **tax, mechanics and municipal liens as `money`** (not `other`). They are separated
  by case type (`Commonwealth/Federal Tax Lien`, `Mechanics/Municipal Lien Claim`) and kept apart
  from the genuine civil money count.
- The recorder index has no materialized parcel links (`instrument_ref` is document-to-document only),
  **but each deed prints the roll's parcel number in its legal text** (`Parcel: 010-4F35-20V`), which
  nothing read before (PR #458, line 5). The build parses it and forms the roll UID as that value plus
  `-0000`, first group padded to three digits — a **93.1% join** to real parcels (91.7% of deeds),
  computed at query time (stored rows unchanged). So owner identity is the county **owner-of-record list**
  (`owner_snapshot`, as of **2023-04-10**), corroborated by a recorded sale deed (`pa.butler.last_sale`)
  and by the recorder's own deeds. Parcels in **`pa.butler.sheriff_sales`** are dropped; a parcel with a
  **later recorder deed to a different company after the list date is dropped** (sold since — the name
  match ignores spacing, so `A B C` and `ABC` count as one company). Value is the `assessed_value`
  column (Butler's `appraised_land`/`bldg` are null) — assessed, not market.

Step counts — **genuine company money judgments ≥ $30,000, excluding tax/liens**, by judgment and case:

| Age (entered_on) | Judgments | Cases | Companies |
|---|--:|--:|--:|
| under 5 years | 267 | 232 | 180 |
| over 5 years | 214 | 157 | 160 |
| **all** | **481** | **389** | **336** |

Tax/mechanics/municipal liens kept apart (≥ $30k): 191 judgments / 175 cases / 140 companies.

Confirmed company-owned parcels: **8,407** across 2,956 companies (534 dropped as sold after the list,
caught by a later recorder deed the owner list could not show). Companies that are both a ≥ $30k
genuine-money debtor and a confirmed owner: **13 leads** (`data/derived/pilots/butler/leads.jsonl`,
each fact cited by `judgment_uid`, `case_type`, `parcel_uid`, last-sale date, `source_id`). The
owner-list-only tie gave 16; the recorder papers removed 3 whose single lead parcel had been sold to
another company in 2023–2026, and trimmed parcels off two more.

### Second check by hand (Butler)

- **50 parcel ties** (last-sale deed → parcel): **50 of 50 right** — each resolves to a real
  owner-list parcel (8,419 of 8,419 overall).
- **Recorder-paper tie** on the 13 leads' **30 parcels**: 7 are independently confirmed by a recorder
  deed naming the company as grantee (6 where it is the latest deed on record); the other 23 have no
  recorder-deed coverage and rest on the owner list + last_sale, none with a later deed out.
  Per-parcel status in `recorder_paper_ties.csv`.
- Lead names were read across the judgment and owner sides: all are the same real company
  (consistent LLC/LP/INC forms, e.g. a limited partnership on both sides), no collisions.
