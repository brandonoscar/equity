# Refusing a county day in the wrong shape

`src/equity/quality/shape.py` compares a new day with the source's last 100 good days before it is
stored. It is counts and arithmetic only: how full each column is, how much is typed OTHER, how
many documents name one or several people and which sides, whether the dates fall on the day asked
for, the size of amounts, the pattern of numbers and ids, and how many records led to a row in each
table. No name, number or address is kept in `_shape.json`.

**It is not switched on.** Nothing calls it yet; the lines below are for the owner of `lake.py`.

## What happens to a day that is off

1. Its rows go to `_aside/<part>/` with the reason in `_aside/<part>.json`, not to the source's tables.
2. The day stays unfinished, so the next build asks the site for it again.
3. At three such days in a row the source is stopped, the way one whose site refused us is.
4. A real change looks the same as damage. `python -m equity.quality.shape accept <source_id>`
   says it is real: the measures that moved are learned again and the stop is lifted.

A source with fewer than 20 good days is not judged. A part that does not say which dates it covers
(a parcel roll, a feed poll) is not judged either: `equity.quality.fill` guards refreshes of those.

## Measured 2026-12-28

Undamaged days: eight counties read to this machine (Klamath, Lincoln, Malheur, Tillamook, Umatilla
and Wasco OR, Missoula MT, Falls TX), each day judged by the 100 before it.

| | |
|---|---|
| days judged | 7,469 |
| flagged | 44 (0.6%) |
| most in a row | 2, so no source would have been stopped |

One of the 44 is a real change: Falls County stopped giving book and page numbers on 2026-09-21.

Damage: each column of a day's answer renamed and blanked, each pair of neighbours swapped, the
whole row shifted by one. "Stopped" is the loader itself refusing the answer. Damage that changed
nothing we store, or fewer than five rows, is left out.

| tried on | caught | stopped | missed | caught or stopped |
|---|---|---|---|---|
| 120 real days of six of those counties, judged by their own earlier days | 1,475 | 652 | 216 | 91% |
| the saved samples of all sources (3,662), each judged by itself alone | 43,479 | 3,719 | 26,055 | 64% |

The second row is a floor: a sample is often 25 rows, and one sample says little about what is
normal. By kind, on real days: renamed 716 of 782, blanked 636 of 761, swapped 660 of 685,
shifted 115 of 115.

## What it cannot see

- A column few documents fill: cross-references at Klamath, Lincoln, Tillamook and Umatilla, legal
  text at Klamath and Tillamook. One day without it is ordinary. 172 of the 216 misses.
- Grantor and grantee swapped, where most documents are of a type that does not say who is which
  (Falls, Umatilla). The counts are the same either way.
- A day with fewer than five values in a column.
- XML and CSV samples were not damaged, only JSON ones.
- False alarms were not measured on courts, tax lists or parcels, only on recorder indexes.

## Lines for the owner

`src/equity/lake_sync.py`, in `STATE_FILES`, so each machine starts with the source's last days:

```python
    "_shape.json",  # equity.quality.shape: the last good days, as counts
```

`src/equity/lake.py`, in `build`'s `load`, just before `counts = export_part(work_db, out, part)`:

```python
            with duckdb.connect(str(work_db), read_only=True) as con:
                shape.guard(con, out, part, params, on=False)  # True once Brandon says so
```

`src/equity/lake.py`, first line of `_leaves_the_rest`, so three bad days stop the build:

```python
    if isinstance(error, shape.Paused):
        return False
```

and `from equity.quality import shape` at the top. With `on=False` it stores everything as now and
prints `shape warning <source> <part>: ...`; that is the way to see its false alarms on courts and
tax lists before it may stop anything. `tests/test_shape.py` runs these lines against a real build.

`src/equity/refresh.py`, in `due`: a source with `_stopped.json` is skipped by `lake hosts` but not
by the refresh, so a paused source would be tried again at its next refresh:

```python
        if (src / STOPPED).exists():
            continue
```
