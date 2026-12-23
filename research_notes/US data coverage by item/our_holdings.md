# What the lake holds (measured 2026-12-22)

Counts only; no names were read.

- Parcels, owners, values: file statistics in `_lake_catalog` (built 2026-12-22), plus the jurisdiction, owner_seq and tax_year columns of files spanning more than one value. Raw rows: 159,104,587 parcel, 141,567,286 owner_snapshot, 112,657,185 parcel_assessment.
- After taking the largest source per county and capping at the Regrid county count: 119,367,851 parcels, 102,457,217 with a first owner, 89,637,074 with a value.
- Documents by type and year: the doc_type, jurisdiction and recorded_on columns of `instrument`, for all sources except permits, violations and appeals. 109 sources with many files were sampled (48 to 80 files) and scaled to their exact row totals.
- Largest source per county, year and type, summed:

| Type | All years | 2000-2025 | 2016-2025 | 2024 | 2025 |
|---|---:|---:|---:|---:|---:|
| Deeds | 57,494,249 | 45,710,474 | 27,130,097 | 2,512,605 | 3,643,465 |
| Mortgages, deeds of trust | 14,415,793 | 10,233,259 | 4,089,632 | 257,046 | 346,392 |
| Releases | 14,300,038 | 11,202,754 | 5,040,965 | 321,363 | 423,677 |
| Assignments | 4,599,448 | 2,702,447 | 973,493 | 82,467 | 73,555 |
| Lis pendens | 644,007 | 561,244 | 150,872 | 10,044 | 11,958 |
| Federal tax liens | 872,921 | 604,955 | 160,011 | 10,759 | 9,374 |
| Mechanics liens | 38,300 | 25,438 | 18,495 | 2,189 | 1,317 |
| HOA liens | 53,036 | 53,006 | 34,379 | 1,387 | 31 |

- Deeds in 2025 are inflated by appraisal-roll and last-sale snapshots, so the report uses 2016-2024: 23,482,306 (2.6M a year), or 16,226,799 (1.8M a year) without those snapshots.
- Bankruptcy dockets filed 2000-2025 (`us.courtlistener.bankruptcy_dockets`): 24,698,986. No year exceeds the US Courts filing count.
- Federal money judgments (`us.fjc.idb.direct.civil_judgments`): 430,832, every qualifying row of the June 30, 2026 FJC file.
