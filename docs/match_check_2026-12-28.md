# Hand-check of 300 stored matches outside NY/PA (OH, AZ, LA), 2026-12-28

Names, fact sheets and per-case verdicts stay private (`data/derived/match_check_2026-12-29/`, git-ignored); this page carries counts and causes only.

## Which states, and why not FL and TX

The ask was FL, OH, TX and two more. The shared bucket holds stored weekly-match output for
only seven runs: OH, AZ-COCHISE, AZ-PIMA, LA-EBR, NH, NJ and PA-ALLEGHENY. NH and NJ have
zero matches. FL and TX have no stored output. Running the matcher for either would need
11 to 25 GB of downloads (9.8 GB of it CourtListener bankruptcy dockets, which every run
reads), against a 2 GB cap.

So the sample is OH plus two Arizona counties and one Louisiana parish. Matches were picked
by hash from each run's stored `matches.parquet`. Each fact sheet was built from the lake
tables of the debt and owner sources (396 MB downloaded). Five agents read 60 cases each by
hand, against one brief (`brief.md`).

The stored runs hold only these rules: there are no C (name only) matches in any of them, and
OH and Cochise hold no B (review) matches beyond what is sampled.

## Share right per grade

"Right" means the stored grade is what the evidence supports (right + right_note).

| Stored grade | Cases | Right | Under (should be higher) | Over | Wrong (false match) | Unsure |
|---|---|---|---|---|---|---|
| A (auto) | 140 | **140 (100%)** | 0 | 0 | 0 | 0 |
| B (review) | 160 | **76 (47.5%)** | 76 (47.5%) | 0 | 7 (4.4%) | 1 |

No A was wrong: the same result as the NY/PA check.

By run and rule:

| Run | Rule | Stored | Cases | Right | Under | Wrong | Unsure |
|---|---|---|---|---|---|---|---|
| OH (Clermont, Mahoning) | lien_names_parcel | A | 100 | 100 | 0 | 0 | 0 |
| AZ-COCHISE | lien_names_parcel | A | 40 | 40 | 0 | 0 | 0 |
| AZ-COCHISE | org_name_county | B | 40 | 40 | 0 | 0 | 0 |
| AZ-PIMA | person_name_street_city | B | 30 | 0 | 29 | 0 | 1 |
| AZ-PIMA | org_name_county | B | 30 | 29 | 1 | 0 | 0 |
| LA-EBR | org_name_county | B | 60 | 7 | 46 | 7 | 0 |

## Causes

### Under-graded B (76): two config bugs and one policy question

1. **LA-EBR does not use the liens' parcel ids (bug).** `STATES["LA-EBR"]` has no
   `parcel_on_lien`, which OH and AZ-COCHISE set. Its adjudicated-parcel liens name 4,496
   parcels, and 4,495 of them are on the roll, yet the run stored no `lien_names_parcel`
   match at all (its `summary.json` shows `debtors_matched_auto: 0`). Of the 46 under-graded
   cases, 8 are liens that name the matched parcel itself.
   - Reproduce: `STATES["LA-EBR"].get("parcel_on_lien")` is None. In
     `la.ebr.adjudicated_parcels/instrument_parcel`, 4,496 distinct parcel_uid, all in
     `la.eastbatonrouge.parcels/parcel`.
2. **The Baton Rouge roll never fills the owner's city or ZIP (bug).**
   `config/counties/22033.yaml` maps `mail_line2: OWNER_CITY_STATE_ZIP`, one string that is
   "not split". All 309,882 owner addresses in `la.eastbatonrouge.parcels/address` have a
   null zip5 and an empty city. About 145,691 of them carry the whole "... LA 70xxx" in
   line1, so their norm_key has no city or ZIP. The debtor and owner address keys therefore
   never meet (0 shared norm_key), and no address rule can fire. 42 cases have a debtor
   address exactly equal to the owner mailing as printed.
   - Fix: split line2 into city, state and ZIP, as other county rolls do.
3. **Pima situs addresses carry no ZIP (policy question).** 29 of 30 `person_name_street_city`
   matches have the same full name and the same street and city as the parcel's situs. The
   rule is review by design whenever a ZIP is missing. Auto on street and town is approved
   only for CT (`street_town`, 2026-11-22). Whether AZ-PIMA should get the same is the
   owner's call: it is not a bug.

The other 5 under cases:
- 4 are LA business pairs at neighbouring addresses in one ZIP, which `org_name_zip` would make auto.
- 1 is a Pima business whose address equals the situs.

### Wrong B (7, all LA-EBR org_name_county)

- 4 are the federal housing agency (HUD) as the owner: a generic or public name. These should
  be rejected like any public body.
- 3 differ in company form (INC vs LLC). In two of them the mailing address is the same, so
  the company may have converted; only a registry check would settle it.

`org_name_county` compares the name without its form, which lets INC and LLC meet. Screening
public owners from it (HUD) would remove 4 of the 7.

### Notes on right matches (A right_note 18, B 1)

- **Public owners on parcels a lien names** (OH: two city land-bank cases and one city): the
  match is correct, but the owner is a public body, so it is not a lead.
  `lien_names_parcel` does not screen public owners. This is a question for the owner, as in
  the NY/PA check.
- **Owner changed** (3), plus a household co-debtor or spouse (2) and an estate executrix (1):
  correct for a debt against the parcel, flagged for the buyer.
- **Name faults** (OH): 2 debtor names cut off after "&", 1 acronym or dba, and 1 surname
  spelled one letter differently.
- **Cochise lien dates:** 4 cases are dated 2027 or 2029. `az.cochise.tax_liens` dates each
  lien on January 1 of the year it becomes foreclosable (`date_field: foreclosureyear`; no
  sale date is published). 1,994 liens carry 2027 to 2029. The documented choice puts the
  debt date about three years after the sale, which shortens lien age and shifts the
  after-the-debt transfer badges.
- **1 unsure:** a Pima debtor ref whose party row is not in the source (`found: false`).

## Data used

- Downloaded: 14 MB of stored match output (4 runs) and 396 MB of lake tables (11 sources,
  read-only).
- Changed: nothing stored.
