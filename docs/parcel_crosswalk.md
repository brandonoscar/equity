# Parcel numbers that don't line up between lists

A debt that names its parcel (`instrument_parcel`) is matched to the parcel's owner
(`lien_names_parcel`, grade A) only when its `parcel_uid` equals the owner roll's. Some lists
print a county's numbers another way: extra leading digits, separators, missing zeros, or a
different layout. `src/equity/matching/parcel_crosswalk.py` measures how often each list's
numbers reach the roll, and `config/parcel_id_rules.yaml` holds the per-county rules that
rewrite them.

```bash
uv run python -m equity.matching.parcel_crosswalk rates --lake data/lake --run KY
```

```bash
uv run python -m equity.matching.parcel_crosswalk search --lake data/lake --source ky.jefferson.tax_sale_bills --owners ky.jefferson.parcels --county 21111
```

```bash
uv run python -m equity.matching.parcel_crosswalk check --lake data/lake --source ky.jefferson.tax_sale_bills --owners ky.jefferson.parcels --county 21111 --steps '[{"drop_left": 2}]'
```

- `rates` prints each debt list's join rate by county. It exits 1 with an `ALARM` line when a
  list names 100 or more parcels of a county that has a roll and fewer than 2% of them join.
- `search` tries the plain rules (drop leading or trailing characters, drop separators, strip
  or pad zeros) and lists those that join the most numbers.
- `check` tests one rule. It must be **one-to-one** (no two different printed numbers land on
  one roll number). It must also be **confirmed**: the pairs it joins share a debtor name with
  the owner, or a street address with the situs. They must do so about as often as pairs
  joined as printed, and at least 5 times as often as random pairs.

The rewritten number is joined **beside** the printed one (a `UNION`), never in its place, so a
rule never loses a match. Taking a rule out of the file takes it out of the match.

**Two numbers that read alike once their separators go.** `1-23` and `12-3` are two parcels,
but dropping the dash makes both `123`. Two printed numbers count as one parcel only when they
have the same letters and digits and either one prints no separators or both put them in the
same places (`printed_alike`). `check` counts any other pair on one roll number as a collision,
and the matcher drops a rewritten number that such a pair reaches, so neither debt lands on a
house that may be the other's. The printed number still joins as printed.

## Accepted: Jefferson County KY (Louisville)

`ky.jefferson.tax_sale_bills` prints 14 characters, two leading district digits and then the
roll's 12-character id (`DD` + `NNNNNNNNNNNN`). The county roll and the delinquent tax bills both
print 12. Rule: `drop_left: 2`.

| Measured on the full stored list | Count |
|---|---:|
| Numbers printed | 3,569 |
| Join the roll as printed | 0 |
| Join with the rule | 1,985 |
| Different printed numbers landing on one roll number | 0 |
| Rule pairs whose debtor street address is the parcel's situs | 1,826 of 1,985 (92%) |
| Same, for `ky.jefferson.delinquent_tax_bills` (no rule needed) | 1,825 of 1,984 (92%) |
| Same, random pairs | 0 of 3,569 |

KY run on the stored data (`resolve --state KY`). The rule needs the two lines below, so these
counts come from a local, uncommitted copy of `resolve.py` with them applied:

| Run | Matches | Auto | `lien_names_parcel` |
|---|---:|---:|---:|
| Before (PR 361) | 13,339 | 271 | 0 |
| `parcel_on_lien: True` for KY | 21,169 | 8,196 | 7,925 |
| plus the Jefferson rule | 23,154 | 10,181 | 9,910 |

The rule adds 1,985 auto matches and removes none. 1,984 of those 1,985 parcels were already
matched through the delinquent tax bills. So the rule ties a second debt, the tax-sale bill,
to parcels we already had, and adds one new parcel.

## Accepted: Dauphin County PA recorder index

`pa.dauphin.recorder_index` prints five groups (`NN-NNN-NNN-000-0000`); the county roll prints
the first three. Rule: drop a last `-000-0000`, and leave every other ending as printed (it may
be a unit inside the parcel).

| Measured on the full stored index | Count |
|---|---:|
| Parcel numbers printed | 82,057 |
| Join the roll as printed | 0 |
| Join with the rule | 80,622 |
| Different printed numbers landing on one roll number | 0 |
| Document and parcel links that join (of 323,460) | 320,856 |
| Of those, a borrower or buyer with exactly today's owner's name | 153,549 (48%) |
| Same, random pairs | 2 of 114,393 |

Papers go back to December 2016, so many name an earlier owner; that is why 48% is not higher.

```bash
uv run python -m equity.matching.parcel_crosswalk check --lake data/lake --source pa.dauphin.recorder_index --owners pa.dauphin.parcels --county 42043 --roles borrower grantee --steps '[{"replace": {"pattern": "^(\\d{2}-\\d{3}-\\d{3})-000-0000$", "with": "\\1"}}]'
```

These are mortgages, deeds and releases, not a debt list, so the rule is marked `index: true`:
the **search index** applies it (`apply_to_index`, run by `search_index` build and compact), which is where
the packet, the title report and `--parcel` read recorded documents. The roll's number takes the
printed one's place there, because one deed on two numbers would read as two parcels sold.
`instrument_parcels.method` ends in `parcel_id_rule` on those rows. The lake keeps the printed
number. After taking the rule out, index the source again (`build --only
pa.dauphin.recorder_index --force`) and run a full `compact`, which rebuilds the tables worked
out from it.

**A tied mortgage is not known to be unpaid.** The index holds 109,447 releases, but nothing in
them names the loan they pay off, so none is linked. Every tied mortgage (97,439) therefore
counts as open. In a 1-in-50 sample, about half (969 of 1,871) had a later release on the same
parcel with the same borrower's name. Read `open_mortgages` and `open_principal` here as
"recorded", not "owed", until releases are linked.

One parcel, a timeshare resort, takes 3,480 of the documents. The recorder does print its
number on them; the total says nothing of what that parcel's owner owes.

The weekly match does not read this recorder index, so the rule adds nothing to it yet.

## Lines for the owner (`src/equity/matching/resolve.py`, cross-linking session)

1. In `connect()`, replace the `d_lot` view with the crosswalk's, which is the same view plus
   one `UNION` branch per rule:

   ```python
   from equity.matching.parcel_crosswalk import d_lot_sql

   con.execute(d_lot_sql())
   ```

   in place of

   ```python
   con.execute("CREATE TEMP VIEW d_lot AS SELECT instrument_uid, parcel_uid FROM d_lot_raw "
               "UNION SELECT l.instrument_uid, s.b FROM d_lot_raw l "
               "JOIN parcel_succ s ON s.a = l.parcel_uid")  # fmt: skip
   ```

2. In `STATES["KY"]`, add `"parcel_on_lien": True`. Without it KY reads no `instrument_parcel`
   at all, and the rule has nothing to act on. On its own this adds the 7,925 matches above.
   PR 361 left it off because it adds matches only to lists KY already read.

## Candidates found but not confirmed

These were found on one stored part of each list (`search`). Confirming one needs the list's
party and address tables and the roll's owners. Those were not downloaded: this work's 2 GB
download budget was used up (see the PR). None of them is in `config/parcel_id_rules.yaml`.

| Debt list | County | Printed | Roll | Rule found | Joins in the sample |
|---|---|---|---|---|---|
| `pa.adams.sheriff_sales` | 42001 | `99-999-9999-999`, `99999-9999-999` | `99999-9999---999` | 4 `replace` steps to the roll's fixed layout (below) | 509 of 618, against 295 as printed; 0 collisions |
| `al.macon.tax_lien_auction_2026` | 01087 | `9999999999999.999` | `9999999999999999` | `keep_alnum` | 817 of 822 |
| `il.bond.tax_sale_certificates` | 17005 | `99-99-99-999-999` | `999999999999` | `keep_alnum` | 183 of 183 |
| `il.boone.tax_sale_certificates` | 17007 | `99-99-999-999` | `9999999999` | `keep_alnum` | 271 of 278 |
| `il.jefferson.tax_sale_certificates` | 17081 | `99-99-999-999` | `9999999999` | `keep_alnum` | 600 of 643 |
| `pa.bradford.sheriff_sales` | 42015 | `99-999.99-999-999-999` | `9999999999999999` | `keep_alnum` | 83 of 165 |
| `ne.dor.delinquent_real_property` | 31153 and 6 more | `99999999` | `999999999` | `pad_left: 9` | 418 of 792 (31153) |

Adams PA steps (the form with no extension, `NNNNN-NNNN`, is left alone, because assuming `---000`
for it is a guess):

```yaml
steps:
  - {replace: {pattern: '^(\d\d)-([0-9A-Z]{3})-', with: '\1\2-'}}
  - {replace: {pattern: '^([0-9A-Z]{5}-\d{4})-+(\d{3})$', with: '\1---\2'}}
  - {replace: {pattern: '^([0-9A-Z]{5}-\d{4}[A-Z])-+(\d{3})$', with: '\1--\2'}}
  - {replace: {pattern: '^([0-9A-Z]{5}-\d{4}[A-Z]{2})-+(\d{3})$', with: '\1-\2'}}
```

## Lists whose numbers share no pattern with their roll

The scan read one stored part of every debt list that names parcels, and one part of each owner
roll. It found 32 debt list and county pairs whose sampled number shapes (a digit as 9, a letter
as A) match none of the roll's. The table above has those where a rule was found. No plain rule
was found for:

- `ar.cosl.unsold_tax_parcels` (05051)
- `ca.el_dorado.tax_sale` (06017)
- `ca.nevada.recorder_index` (06057)
- `ca.sonoma.defaulted_tax` (06097)
- `mn.brown.delinquent_taxes` (27015)
- `mn.wadena.delinquent_taxes` (27159)
- `mo.saline.tax_sale` (29195)
- `nd.grand_forks.delinquent_taxes` (38035)
- `ri.east_providence.tax_sale` (44007)
- `ri.pawtucket.tax_sale` (44007)
- `sc.orangeburg.delinquent_taxes` (45075)
- `ne.dor.delinquent_real_property` in 31037, 31039, 31049, 31061, 31007, 31099, 31121, 31129
  and 31137. The roll prints `9999999.99` (a decimal suffix) and the list prints 6 to 9 digits.

Not checked:

- The one-part sample. A statewide roll's part holds only some counties, and for 619 list and
  county pairs it held none of the list's county.
- Counties outside the four runs held whole (OK, KY, MT, AK). There `rates` and the alarm were
  run on the full data.
