# Dates that cannot be true

County files print dates nobody checked: `7202-02-04` for a deed, `0001-01-01` for a blank one.
`src/equity/quality/date_rules.py` has one rule for every date column of every fact table. The
printed value is kept. It is never used to order anything.

## What one bad date does

A match run is dated by its latest record (`as_of`), and every age is counted from that day. In a
test lake with one deed dated 7202, the whole run is as of 7202-02-04, each lien is about 5,000
years old, and a mortgage dated in the year 1 is senior to every other lien on its parcel.

The stored runs have it too (read 2026-12-28 from the tails of `derived/<run>/derived_fact.parquet`,
all six runs that hold one):

| Stored run | Its `as_of` | |
|---|---|---|
| az-cochise | 2029-01-01 | the year a tax lien becomes foreclosable, stored as its recording day |
| nj | 2028-11-20 | probably a listed sheriff's sale (not traced to the row) |
| pa-allegheny | 2027-06-27 | the latest court day in the Pittsburgh citations list |
| az-pima, la-ebr, nh | 2026-10-22 | not in the future |

In the first three, lien ages, days past maturity and redemption days left are off by six months to
more than two years.

## The rules

| Kind | Too late | Columns |
|---|---|---|
| has happened | more than 1 day after the file was read | recorded, signed, filed, entered, died, sold |
| may be to come | more than 3 years after | sales: `EXECUTION` and `NOTICE_OF_SALE` documents, `LIS_PENDENS` in a `*sale*` source |
| a term | more than 100 years after | maturity, expiry, redemption and sale deadlines |
| ours | not checked | `observed_on` and the like, which the loader fills |

Any date before 1700 is wrong for the first three. The day of slack is for time zones.

- `issues(by_table)` makes the `data_issue` row (`impossible_date`) that keeps the printed value.
- `cleaned(table, src, have)` is what a reader selects from: the same rows, with an impossible date
  as NULL. The lien tools already show an undated document last and leave it out of the order.
- `latest(column, table)` gives a run its `as_of`: the last record up to today. A real sale set for
  next year must stay in the data, but it must not date the run.
- `quality/gates.py` reports `impossible_date` for each table.

## Counted on the stored rows

The stored audit listed 145 sources with a date before 1700 or after today. I read the rows of
142 of them (2026-12-28):

- **59 sources hold 12,346 impossible dates.**
- **86 sources hold 3,496 real days to come**, nearly all sheriff and foreclosure sales. They stay.
- Not counted: `ny.nyc.acris.real` and `ma.statewide.last_sale` (1.9 GB together), and
  `tx.guadalupe.constable_sales`, which storage listed as empty.

What the impossible ones are:

- **A different day in the recording column** (about 11,700). Short-term rental
  licences store the expiry day (San Diego 8,431, Sacramento 490, Seattle 374, Scottsdale 193). Cochise AZ tax
  liens store the year a lien becomes foreclosable (1,994). Craven NC stores the day an account
  goes to the attorney (171), Pittsburgh citations the court day (53), and Tarrant TX writs the
  sale day as the judgment day (8).
- **The rest**: 632 rows in 51 sources, among them typos such as 7202, 9999, 3926, 0965 and 0001.
  The largest are Utah County's recorder index (269) and Dallas CAD (92).

The Cochise, Craven and Tarrant rows are debts. They keep their place in the data and lose only a
date that was never their recording day.

## Lines for the owner

This PR changes no reader and no loader, so nothing uses the rule until these lines go in. I ran
them on a copy of the branch: 7,461 tests passed.
One failed, the repository tidiness test, because the copy had no git folder; it passes here.

1. `ingest.load_fetched`, after `privacy.scrub`:
   `if odd := date_rules.issues(by_table): by_table.setdefault("data_issue", []).extend(odd)`
2. `matching/resolve._view`, before the `CREATE TEMP VIEW` that uses `src` and `have`, and the same
   line in `court_land._view`: `src = date_rules.cleaned(table, src, have)`
3. `matching/bankruptcy._select`: `FROM {date_rules.cleaned(table, src, have)}`
4. The run's date, in place of `SELECT max(...)`: `derived_facts._max_date`
   (`date_rules.latest(col, table)`), `lien_status.compute` and its judgment half
   (`latest("recorded_on", "m_inst")`, `latest("recorded_on", "debtors")`), `decisions.as_of`
   (`latest("recorded_on", "debtors")`).
5. `search_index.index_source` and `index_supplements`: read
   `date_rules.cleaned(lake_table, "read_parquet(?, union_by_name = true)", have)`. Every search,
   title, claim and forensic tool reads these tables. Raise `INDEX_VERSION` with it.
6. `chain_of_title._current(files, table)`: `cleaned("instrument", ...)` for its two instrument
   reads.
7. `schema/temporal.open_encumbrances_as_of`: read `cleaned("instrument", "instrument", ...)` for
   both instruments.
8. Config: `az.cochise.tax_liens`, `nc.craven.tax_foreclosures`, the licence lists and
   `tx.tarrant.constable3_writ_sales` map a day that is not the recording day into `recorded_on`
   or `entered_on`. That is theirs to correct at the source.

## Not done, not checked

- No stored row was changed. The three stored runs above keep their dates until they are run again.
- `matching/sale_watch.py` reads sale lists and wants coming days; it needs no line. It was not run
  against planted dates.
- `lake.build_catalog`'s view hands out raw rows. SQL written against it still sees the printed
  value.
- A wrong date that is still possible (2016 for 2006) is not caught.
