# Proposal: link EPA sites to parcels (audit H7)

Status: **all five decisions approved by the owner 2026-12-10, and built**: the
`environmental_site` table (V0035), Phase 1 (judicial-case facilities), the ECHO Exporter
adapter (`us.epa.echo.exporter`), the run table `environmental_sites`, the geocoder review
rule and the search `environmental_site_on_lead`. Superfund (SEMS) and Brownfields (ACRES):
robots.txt allows the EPA pages, but no bulk download file was found on them (the ACRES
data page returned 404), so neither is built. Nothing below changes a debtor match, a total
or a lead's place in a list.

## What it adds

A fact for each lead: "an EPA-tracked site sits at this parcel's property address", with the
site's program, name, EPA ids and the source row. It is a flag next to the lead, never a
reason to drop one, and it says nothing about who is liable or whether any federal lien
exists. Those are questions for counsel.

## Why a new method needs approval

The repo has no parcel shapes in the lake (`parcel_geometry` is empty), so a site can't be
placed on a parcel by its coordinates. The only way to tie a site to a parcel today is its
street address, and that is a new kind of link. Each rule below either reuses an approved
comparison or is review-only.

## Link rules

| Rule | Test | Level |
|---|---|---|
| `site_situs_address` | The site's street line + ZIP 5 equals one parcel's property (situs) address, under the approved `addr_key` (USPS suffixes, punctuation, ordinals: the 2026-11-22 and 2026-11-27 approvals). Where a state's parcels have no ZIP (CT), street line + town (`town_key`), as the matcher already does | linked |
| `site_situs_address_shared` | The same test, but more than one parcel has that address (condos, multi-lot sites) | not linked: listed for review with every candidate parcel |
| `site_geocoded_segment` (optional) | Census-geocoded site and parcel addresses: same house number, street, TIGER segment and side (the `review_geo` label) | review only, never linked |

These are the same rules the code-lien step uses to tie a cited property address to a parcel
(`resolve.LOTS_SQL`: one parcel only, ambiguous names none). There is no distance, radius or
similarity score: no new cutoff. Coordinates are stored for a later step, unused here.

Not used: a facility's mailing address (often a corporate office), the owner's mailing
address, name matching between the site and the owner, and anything within N feet.

## Sources

Phase 1 uses only data the repo already loads. Phase 2 adds free EPA files and needs your
go-ahead after their terms and robots.txt are read (nothing is fetched until then).

| Phase | Source | What it gives | Status |
|---|---|---|---|
| 1 | `us.epa.echo.judicial_cases`, CASE_FACILITIES (already downloaded) | Facilities named in EPA civil judicial cases with a penalty or cost recovery: registry id, name, street, city, state, ZIP | Loaded today only as an address on a matching debtor. The adapter would also keep each facility as a site row |
| 2 | ECHO Exporter (`echo.epa.gov` data downloads) | Regulated facilities with address, coordinates, program ids and compliance and enforcement flags | Free bulk download; terms and robots not yet read |
| 2 | Superfund sites (SEMS: NPL and non-NPL) | Site name, address, NPL status | Free download; terms and robots not yet read |
| 2 | Brownfields (ACRES) | Property name, address, assessment and cleanup status | Free download; terms and robots not yet read |

## Where it shows up

- Lake fact table `environmental_site` (new migration): `site_uid`, `program` (judicial_case,
  echo, superfund_npl, superfund_other, brownfield), `registry_id`, `program_id`, `name`,
  `address_id`, `status`, `status_on`, `lat`, `lon`, plus the usual provenance. One row per
  site per source; the FRS registry id ties a site across sources.
- Run table `environmental_sites`: one row per (parcel, site) for matched parcels, with the
  rule, the site's fields, `source_uri`, and for shared addresses the count of candidate parcels.
- `debtor_summary.environmental_sites`: the count of linked sites on the debtor's matched
  parcels (0 when none). Nothing is subtracted from any value.
- Search `environmental_site_on_lead`: leads with a linked site, largest open claims first.

## Decisions for the owner

1. Approve `site_situs_address` as a link (same `addr_key` or `town_key`, exactly one parcel).
2. Approve `site_geocoded_segment` as review-only, or leave it out.
3. Approve Phase 1 (the judicial-case facilities already downloaded).
4. Approve reading the terms and robots.txt for the three Phase 2 sources. Each is then built
   only if both allow it.
5. Approve the new `environmental_site` fact table (one schema migration).

## Limits to know

- Address-only linking misses sites whose listed address is a road frontage, an intersection
  or a range ("1200-1300 RIVER RD"). Those stay unlinked, not guessed.
- Big sites often span many parcels; only the parcel at the listed address is linked.
- A site record says EPA tracked the location under a program. It doesn't say the current
  owner caused anything or that any lien was filed.
