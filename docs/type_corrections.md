# Bringing lien and release codes out of OTHER

A recorder config maps each county code to a canonical `doc_type`; an unmapped code falls to
`OTHER`, where a lien/judgment search cannot see it. `quality/hidden_types.py` already flags the
codes whose **name** clearly says lien, judgment, or the release of one, yet sit in OTHER. This
step gives each of those its **exact** type, where the type can be *read* (never guessed), and
leaves the rest for a human.

Everything here is a **proposal**. It changes no config and retypes no stored row. Turning a
correction on — rewriting a `codes:` table, or retyping stored documents — is the owner's call.

## The numbers (from the configs' own code tables, no download)

- **2,080** clear lien/release codes sit in OTHER, across **232** counties.
- **1,059** get a confident exact type; **1,021** go to a review list.
- Confident by how the type was read: **262 learned** (other counties already map the same name
  to one lien/release type, ≥90% agreement) · **797 name** (the name itself states the kind).

Proposed types:

| type | codes |
|---|---:|
| RELEASE | 623 |
| STATUTORY_LIEN | 112 |
| JUDGMENT_LIEN | 98 |
| PARTIAL_RELEASE | 89 |
| TAX_LIEN_FEDERAL | 56 |
| MECHANICS_LIEN | 41 |
| HOA_LIEN | 17 |
| TAX_LIEN_STATE | 13 |
| ABSTRACT_OF_JUDGMENT | 10 |

The table itself is `config/type_corrections.yaml` (`corrections:` and `review:`). Regenerate it
deterministically with:

```bash
uv run python quality/hidden_types.py --corrections config/type_corrections.yaml
```

## How the exact type is read, not guessed

1. **Learned.** If other counties already map the same document name to exactly one lien/release
   `doc_type` (≥90% agreement), the OTHER row is simply disagreeing with that consensus, so it
   takes the consensus type. The agreement is computed only over lien/release types, so a name
   some county files as `ASSIGNMENT` or `AFFIDAVIT` never pulls a correction.
2. **Name.** Otherwise the name must state the kind: `FEDERAL TAX LIEN`/`IRS` →
   `TAX_LIEN_FEDERAL`, `STATE TAX LIEN` → `TAX_LIEN_STATE`, `MECHANIC'S`/`CONSTRUCTION LIEN` →
   `MECHANICS_LIEN`, `HOA`/`ASSESSMENT LIEN` → `HOA_LIEN`, `ABSTRACT OF JUDGMENT` →
   `ABSTRACT_OF_JUDGMENT`, a bare recorded judgment → `JUDGMENT_LIEN`; a release/satisfaction/
   reconveyance of a lien/mortgage/deed-of-trust/judgment → `RELEASE`, `PARTIAL` → `PARTIAL_RELEASE`.

Anything the words do not settle is **left in OTHER for review**, e.g. a revoked or rescinded release
(it puts the lien back in force), a bare `TAX LIEN` (state
or federal?), a `RENEWAL`/`CONTINUATION`/`CORRECTION` of a lien (a change, not the lien itself),
an `ASSIGNMENT OF JUDGMENT`, and a `UCC`/financing-statement or transfer-on-death-deed "release"
(not the release of a real-property lien).

## Who owes / who is owed

These rows store both sides as `other`, and so do the liens that *are* mapped correctly — the raw
grantor/grantee → debtor/creditor direction is county-specific and is not carried in the code
table. This step therefore does **not** change party roles; flipping them blindly would make the
creditor look like the debtor. The correct direction per county needs the county's own recording
convention (and, to verify, the stored documents), which is the review follow-up, not a guess to
bake in here.

## What is guaranteed

- A correction only ever moves a code **out of** OTHER. `equity.type_corrections.conflicts()`
  reports any proposed code the live config already maps to another type; the test suite asserts
  that list is empty, so no existing mapping is ever changed.
- Every proposed type is a real lien/release `doc_type` from `config/doc_types.yaml`.
- The committed table equals the generator's output (a test enforces this), so it is reproducible.

Document-level before/after counts (how many stored documents each correction would move out of
OTHER) need the lake and are left for the apply step, which needs the owner's sign-off.
