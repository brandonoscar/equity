# Statewide parcel sources, one file per state

Each `<st>.yaml` turns a free statewide parcel layer into an adapter
(`src/equity/adapters/state_parcels.py`). No code per state.

```yaml
source_id: ar.statewide.parcels
state: AR
layer_url: https://.../FeatureServer/6      # ArcGIS REST layer
order_by: objectid                          # stable paging key (the OID field)
page_size: 1000                             # <= the layer's maxRecordCount
min_interval_s: 1.0                         # politeness
county:                                     # how to get the county FIPS for each row
  field: countyfips
  format: fips3                             # fips3 | fips5 | int | name | code_map
fields:                                     # canonical -> source field, {const: x}, {year_of: datefield}
                                            # tax_year: {as_retrieved: true} when the layer has no roll year
  parcel_id: parcelid                       # required
  owner1: ownername
  total_value: totalvalue
  tax_year: {year_of: camadate}
value_basis: "totalvalue = appraised market value; assessvalue = 20% assessed"
terms:
  url: https://...
  summary: "Free; no license text found"
  checked_on: 2026-11-15
  robots_checked_on: 2026-11-15
  cost_model: free
```

Parcel location (optional, one `parcel_geometry` row per parcel; see
`docs/sources/parcel-geometry.md`):

```yaml
location: server_centroid   # polygon FeatureServer with returnCentroid: one point, no polygon
location: rings             # polygon layer without it (MapServers): centroid computed here
keep_polygon: true          # with rings only: also store the polygon (WKB)
location: point             # point layer: the feature's point
fields: {lat: LATFIELD, lon: LONFIELD}   # or {point: POINTFIELD}: coordinates in columns
```

Homestead from a code the publisher documents (one column, or several exemption-code columns):

```yaml
homestead:
  lookup: [OOI]                      # the source column(s) holding the code
  codes: {H: "Y", D: "Y", N: "N"}    # only codes the publisher defines; anything else is unknown
```

Cite the code table in a comment. A listed code in any of the columns gives its value; codes
that disagree across columns give unknown. `{present: field}` is the looser form: any code at
all is a yes. A plain amount field reads above 0 as yes and 0 as no; use
`{positive: field}` when only some owner-occupants can get the exemption (Ohio's homestead
exemption is for owners 65 or older, disabled owners and surviving spouses), so 0 stays unknown.

Lender named on the roll (optional, one `parcel_lender_listing` row per parcel; rules in
`config/lender_listings.yaml`, meaning in `docs/definitions.md`):

```yaml
lender_listing:
  field: MORTGAGE_COMPANY      # the bank / lender / mortgage-company column
  values: names                # names, or codes when the publisher prints unexplained codes
  none_values: [NO LENDER]     # values with which the publisher says there is no lender
  filler: "[0 -]+|NONE"        # regex: a value that is wholly this says nothing (no row)
```

It is never a recorded mortgage: no amount, date or borrower. A `names` column is pseudonymized
in fixtures, because some rolls put the owner or another person there.

Rules: free sources only. Record what the value fields mean in `value_basis` (source semantics,
not legal conclusions). Owner-name and mailing-address fields are pseudonymized automatically
in recorded fixtures.
