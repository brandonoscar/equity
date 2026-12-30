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

## The worst-joining lists after Louisville (21 rules accepted)

The debt list and county pairs were measured on the full stored lists and the county's whole
owner roll: 136 pairs. 31 of them, after Louisville, joined 0% as printed; all 31 were worked,
largest first, and 21 rules were accepted. Each rule was found from the numbers themselves and checked with `check`:
one-to-one, and confirmed by debtor name or street address against random pairs. Its effect was
then measured with the committed file (`join_rates` with `load_rules()`).

| County | Debt list | Steps | Numbers | Joined before | After | Agree by rule | Agree random |
|---|---|---|---:|---:|---:|---|---|
| Macon AL (01087) | `al.macon.tax_lien_auction_2026` | keep_alnum | 822 | 0 | 817 | 774 of 817 | 0 of 822 |
| El Dorado CA (06017) | `ca.el_dorado.tax_sale` | keep_alnum, drop_right 3 | 174 | 0 | 42 | 41 of 42 | 0 of 174 |
| Bond IL (17005) | `il.bond.tax_sale_certificates` | keep_alnum | 795 | 0 | 783 | 59 of 1162 | 0 of 1179 |
| Jefferson IL (17081) | `il.jefferson.tax_sale_certificates` | keep_alnum | 3,004 | 0 | 2,722 | 1952 of 4405 | 1 of 4740 |
| Brown MN (27015) | `mn.brown.delinquent_taxes` | insert "." at 3, insert "." at 7, insert "." at 11, insert "." at 14 | 69 | 0 | 69 | 51 of 69 | 0 of 69 |
| Saline MO (29195) | `mo.saline.tax_sale` | insert "-" at 2, insert "-" at 5, insert "-" at 8, insert "-" at 11, insert "-" at 14, insert "-" at 18, insert "." at 22 | 130 | 0 | 129 | 126 of 129 | 0 of 130 |
| Banner NE (31007) | `ne.dor.delinquent_real_property` | pad_left 9 | 85 | 0 | 59 | 59 of 59 | 1 of 85 |
| Brown NE (31017) | `ne.dor.delinquent_real_property` | pad_left 9 | 140 | 0 | 140 | 128 of 140 | 0 of 140 |
| Clay NE (31035) | `ne.dor.delinquent_real_property` | pad_left 9 | 231 | 0 | 226 | 200 of 226 | 0 of 231 |
| Colfax NE (31037) | `ne.dor.delinquent_real_property` | pad_left 9, insert "." at 7 | 122 | 0 | 121 | 101 of 121 | 0 of 122 |
| Custer NE (31041) | `ne.dor.delinquent_real_property` | pad_left 9 | 310 | 0 | 306 | 258 of 306 | 0 of 310 |
| Deuel NE (31049) | `ne.dor.delinquent_real_property` | pad_left 9, insert "." at 7 | 30 | 0 | 30 | 26 of 30 | 0 of 30 |
| Franklin NE (31061) | `ne.dor.delinquent_real_property` | pad_left 9, insert "." at 7 | 178 | 0 | 171 | 158 of 171 | 1 of 178 |
| Kearney NE (31099) | `ne.dor.delinquent_real_property` | pad_left 9, insert "." at 7 | 44 | 0 | 44 | 38 of 44 | 0 of 44 |
| Merrick NE (31121) | `ne.dor.delinquent_real_property` | pad_left 9, insert "." at 7 | 71 | 0 | 71 | 62 of 71 | 0 of 71 |
| Nuckolls NE (31129) | `ne.dor.delinquent_real_property` | pad_left 9, insert "." at 7 | 215 | 0 | 210 | 181 of 210 | 0 of 215 |
| Phelps NE (31137) | `ne.dor.delinquent_real_property` | pad_left 9, insert "." at 7 | 61 | 0 | 61 | 58 of 61 | 0 of 61 |
| Sarpy NE (31153) | `ne.dor.delinquent_real_property` | pad_left 9 | 792 | 0 | 782 | 704 of 782 | 0 of 792 |
| Scotts Bluff NE (31157) | `ne.dor.delinquent_real_property` | pad_left 9 | 620 | 0 | 610 | 548 of 610 | 0 of 620 |
| Webster NE (31181) | `ne.dor.delinquent_real_property` | pad_left 9 | 129 | 0 | 129 | 117 of 129 | 0 of 129 |
| Orangeburg SC (45075) | `sc.orangeburg.delinquent_taxes` | insert "-" at 4, insert "-" at 7, insert "-" at 10, insert "." at 14 | 213 | 0 | 55 | 37 of 100 | 0 of 845 |

In all: **7,577 more parcel numbers join their county roll** (from 0), and no join is lost. A
rule only adds the rewritten number beside the printed one.

Two Nebraska families, one per format of the county's roll:

- 7 counties print a 9-digit roll number; the state's list drops its leading zero (`pad_left: 9`).
- 7 counties print `NNNNNNN.NN`; the list prints it without the point and without leading zeros
  (`pad_left: 9`, then a `.` before the last two digits).

Weakest: Bond IL's pairs agree on name or address 59 times in 1,162 (5%, against 0 of 1,179
random). The list stores few debtor addresses, so most pairs can't agree either way.

Partial on purpose: El Dorado CA joins 42 of 174 (the list's `500` book is not on the roll), and
Orangeburg SC joins 55 of 213 (numbers whose suffix differs from the roll's stay unjoined: folding
them to `.000` would make two numbers one).

Every committed rule has a made-up example in `tests/test_parcel_crosswalk.py`. The test checks
that the example doesn't match the roll format as printed, and that the rule turns it into that
format in Python and in SQL. A new rule without an example fails the build.

All these lists are read by runs that already have `parcel_on_lien` (AL, CA, IL-COUNTIES, MN,
MO, NE-COUNTIES, SC). The rules take effect once `resolve.py` uses `d_lot_sql()` (the line
above).

### Tried and not accepted

| County | Debt list | What was found | Why not |
|---|---|---|---|
| Sonoma CA (06097) | `ca.sonoma.defaulted_tax` | 12 digits = the roll's `NNN-NNN-NNN` + `000`; a `replace` joins 5,251 of 5,274, one-to-one | the list stores no debtor names or addresses, so nothing confirms it |
| Boone IL (17007) | `il.boone.tax_sale_certificates` | `keep_alnum` joins 271 of 278 | the list stores no parties |
| Fairbanks North Star AK (02090) | `ak.fairbanks_north_star.tax_foreclosures` | `strip_zeros` joins 58 of 61 | the list stores no parties |
| Wadena MN (27159) | `mn.wadena.delinquent_taxes` | `R` + the digits joins 186 of 186 | only 9 of 186 pairs share a name or address (under 5%) |
| Cuming NE (31039) | `ne.dor.delinquent_real_property` | the `.NN` family joins 28 of 32 | 28 pairs, under the 30 needed to confirm |

No rule found (different numbering systems, not a format): `ar.cosl.unsold_tax_parcels` (05051),
`ri.east_providence.tax_sale` and `ri.pawtucket.tax_sale` (44007, plat-lot numbers against map
numbers).

Low but not a format problem:

- `ga.gwinnett.delinquent_taxes` joins 20%. The unjoined numbers start with `B` (bills that aren't
  on the real-property roll).
- `nv.clark.*` lists join 37 to 43%. The numbers have the roll's format, and the stored Clark roll
  holds about 302,000 parcels: the roll looks incomplete, so the fix is a fuller roll, not a rule.

### Still unconfirmed

- `pa.bradford.sheriff_sales` (42015) joins 0 of 165; `keep_alnum` joins 83. Its parties were
  not downloaded, so the rule is unchecked.
- `pa.adams.sheriff_sales` (42001): its county roll is not held whole here.

Adams PA steps (the form with no extension, `NNNNN-NNNN`, is left alone, because assuming `---000`
for it is a guess):

```yaml
steps:
  - {replace: {pattern: '^(\d\d)-([0-9A-Z]{3})-', with: '\1\2-'}}
  - {replace: {pattern: '^([0-9A-Z]{5}-\d{4})-+(\d{3})$', with: '\1---\2'}}
  - {replace: {pattern: '^([0-9A-Z]{5}-\d{4}[A-Z])-+(\d{3})$', with: '\1--\2'}}
  - {replace: {pattern: '^([0-9A-Z]{5}-\d{4}[A-Z]{2})-+(\d{3})$', with: '\1-\2'}}
```

## Not checked

- Lists whose county roll is part of a statewide roll larger than 80 MB (the TX, FL, OH, NC, NY,
  IN, NJ, WI, MA, MN and CO statewide rolls, among others): 475 of 754 list and county pairs
  were not measured.
- The rules were not run through the full weekly match: they need the `resolve.py` line first.
