# What the type corrections would change, county by county

An estimate made on 30 December 2026 from a sample of stored files. Storage was only read; no
document was retyped. The corrections are the 1,045 confident ones in `config/type_corrections.yaml`
as cleaned in pull request 449. Applying them needs the owner's yes.

**Short answer:** about **466,000 stored documents** would leave OTHER (give or take 26,000).
About **397,000 are releases**. Until they are typed, the loans and liens they end can look open. About
69,000 are liens we do not see as liens today.

**But two groups should come out of the list first.** They are about 62,000 of the 397,000 releases.

## Take these out before applying

| Correction | Documents | Why it is wrong |
|---|---:|---|
| UCC TERMINATION (28 counties seen) -> RELEASE | 37,000, of which Westchester NY 30,000 | It ends a claim on goods, not a loan on land. `docs/type_corrections.md` says such papers stay in review, but the "learned" rule lets the plain name through. |
| New Castle DE, "MORTGAGE MOD, SUBOR OR RELEASE" -> RELEASE | 26,000 | One code for three kinds of paper. A changed or subordinated mortgage is still open. |

Smaller ones, under 1,000 documents together:

- Washington ID, "MORTGAGE - AFFIDAVITS AND RELEASES": two kinds of paper in one code.
- Klamath OR, "RECONVEYANCE W/O EXTINGUISHMENT OF DEBT": the name says the debt goes on.
- Benton OR, "MORTGAGE - NOTICE OF LIS PENDENS RELEASE": ends a lawsuit notice, not a loan.
- Umatilla OR, "DEED RELEASE (NON MORTGAGE OR TRUST DEED RELATED)" and "MORTGAGE - REQUEST FOR NOTICE
  OF TRANSFER OR ENCUMBRANCE TERMINATION": no loan is released.

A wrong release is worse than a missing one: it can make a property look free of a loan that is
still there.

## By new type

| New type | Documents (estimate) |
|---|---:|
| RELEASE | 363,000 |
| STATUTORY_LIEN | 57,000 |
| PARTIAL_RELEASE | 34,000 |
| JUDGMENT_LIEN | 6,800 |
| MECHANICS_LIEN | 2,400 |
| TAX_LIEN_STATE | 1,200 |
| TAX_LIEN_FEDERAL | 900 |
| HOA_LIEN | 500 |
| ABSTRACT_OF_JUDGMENT | 200 |

## Where it matters most

| County | Releases | Liens | Give or take | Share of its OTHER papers |
|---|---:|---:|---:|---:|
| Polk OR | 35,400 | 100 | 10,900 | 63% |
| Spokane WA | 28,000 | 6,700 | 4,400 | 81% |
| Kitsap WA | 29,300 | 4,300 | 3,900 | 59% |
| Umatilla OR | 32,600 | 800 | 6,900 | 63% |
| Clallam WA | 29,700 | 3,600 | 7,500 | 52% |
| Johnston NC | 28,000 | 0 | 2,600 | 59% |
| Mendocino CA | 22,500 | 0 | 4,600 | 48% |
| Lewis and Clark MT | 19,800 | 900 | 8,500 | 43% |
| Tooele UT | 18,500 | 800 | 4,400 | 23% |
| Box Elder UT | 15,800 | 1,400 | 4,300 | 34% |

Westchester NY (30,000) and New Castle DE (26,000) are left out here: nearly all of theirs are the
two wrong groups above. In Umatilla most are "FULL OR PARTIAL" codes that become PARTIAL_RELEASE, so
the loan stays open there until someone reads the paper.

Every county is in `docs/type_corrections_counts.csv`.

## How it was counted

- 209 sources have a correction. 166 of them have recorded documents in storage; the other 43 have
  none, so nothing would change there.
- Up to 40 stored files were drawn at random from each source (6,566 of 194,394) and every document
  in them was read. The counts were scaled up by the number of files. "Give or take" is the 95% range.
- In 37 sources the sample held no such paper. That does not mean there is none.
- A document counts when it is typed OTHER now and its own words are the correction's code or name.
- Newton GA and Dougherty GA already store "LIEN" as STATUTORY_LIEN, so nothing changes there for it.
- The names were read, not the papers. No new type was checked against a document image.
