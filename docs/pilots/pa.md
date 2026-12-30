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

Butler-specific handling:

- The court **prints no dispositions or satisfactions**: no judgment can be confirmed paid, so
  every money judgment is *presumed open* with lower certainty (stated on the lead).
- The **owner list is from April 2023**; current ownership is as of that date, and recorded deeds
  since then are weighed for "no later deed out".
- Parcels in **`pa.butler.sheriff_sales`** are dropped (the property is in or past a sheriff sale).

<!-- Butler counts and hand-check results: filled when its build completes. -->
