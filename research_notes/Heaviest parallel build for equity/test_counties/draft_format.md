# County reading guide: draft format for the timed test
The three draft guides beside this file (Butler PA, Lucas OH, Lubbock TX) were written in this format as a timed test. They are drafts: nothing reads them. The scripts their notes name were scratch files and are not kept in the repo.

One YAML file per county index. It holds patterns and settings only, never a person's name, address or case. Shared code (not
written yet) will read it, so every entry must be exact and deterministic: a regular expression or a lookup table, no judgement
at run time. Leave a section out when the county does not support it and list it under `not_possible` with the reason.

```yaml
source_id: xx.county.recorder_index
roll: xx.county.parcels            # or the statewide roll used, with its jurisdiction filter
sample: {files: 0, documents: 0, first_day: , last_day: , held_out: "every 2nd file"}
parcel_number:                     # a parcel number printed inside legal_desc_raw
  pattern: ; to_roll: ;            # exact steps that turn it into the roll's parid_raw or parcel_uid
  measured: {doc_group: {n: , printed: , matched_one_parcel: , right: , by_chance: , how_checked: }}
lot_key:                           # subdivision / block / lot, or section-township-range
  patterns: ; aliases: ; ties_through: tied_deed | roll ; measured: {...}
citation:                          # the earlier document a release, assignment or satisfaction prints
  patterns: ; doc_types: ; target_series: ; measured: {n: , printed: , found: , next_page_control: }
sides: {doc_type: which role holds the debtor, with how it was checked}
codes: {raw code now under OTHER: what the document is, only where the wording is plain}
case_number: {pattern: , court: }
address: {pattern: , whose: }
amount: {pattern: }
name_pair: {measured: borrower plus lender picks exactly one open loan, share and share right}
not_possible: [{what: , why: }]
```
"right" means agreement with something the rule did not use (owner on the roll equals buyer or borrower, a printed number, a
printed amount). Always give the chance rate next to it: the same rule against shuffled pairs in the same county.
Tune on one half of the files, report numbers from the other half.
