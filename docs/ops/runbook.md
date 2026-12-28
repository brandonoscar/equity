# Runbook: what runs by itself, and what to do when it doesn't

For someone who has never seen this project. It collects public land and court records from about
3,200 government sources, keeps them in object storage (the "lake"), and matches debtors to the
property they own. GitHub Actions does the collecting. Nobody has to be logged in.

## Look here first

**One issue tells you what is wrong: "Data alarms (this issue updates itself)"** in the
[issue list](https://github.com/brandonoscar/equity/issues). It is rewritten on every check,
worst first. You get a comment (and so an e-mail, if you watch the repository) only when something
new breaks. When nothing is wrong the issue is closed. No open issue and a recent green
`alarms` run means all is well.

The same text on your own machine, without posting anything:

    GH_TOKEN=... uv run python -m equity.alarms --fetch

If the `alarms` workflow itself stops, nobody is told: GitHub cannot report its own silence. Once
a week, check that its [last run](https://github.com/brandonoscar/equity/actions/workflows/alarms.yml)
is less than a day old. GitHub switches off schedules in a repository with no commits for 60 days;
the workflow's page then shows a button to turn it back on.

## What runs when (UTC)

| Job | When | What it does | It worked when |
|---|---|---|---|
| `nightly` | daily 08:41 | Asks every source for a few rows; compares row counts and fields with the day before. | It ends green in under 2 hours and stores `health/<today>.json`. |
| `refresh` | every 6 h, at :47 | Reads again the sources that are due (`config/refresh.yaml`). A bad read never replaces the last good copy. | Half or more of its sources say `refreshed` or `unchanged, carried`. **Green alone proves nothing.** |
| `lake` (Loader) | every 6 h, at :23 | Loads sources not finished yet, a few hours at a time, and picks up where it stopped. | Its builds end `rc=0`. **Green alone proves nothing.** |
| `match` | Mondays 10:13 | Matches debtors to owners, one job per state. | Every state's job is green. |
| `discovery` | Mondays 13:17 | Looks for new government data sets. | Green. It opens an issue when it finds some; that is news, not a failure. |
| `alarms` | after each job above, and every 6 h | Writes the alarm issue. | The issue's first line has a recent time. |

GitHub often starts a scheduled job late, sometimes by more than an hour. A job counts as late only after
the hours in `config/alarms.yaml`.

By hand only: loading a big source, repairing one, and building the search index
(`docs/search.md`).

## What each alarm means, and what to do

Work from the top. Commands run from the repository folder after `make sync`, and need the
storage key in `SUPABASE_SECRET_KEY`.

### Scheduled jobs that did not do their work

Open the linked run. The first red step says why.

| It says | Do this |
|---|---|
| was cancelled before it finished | It ran out of time, or someone stopped it. Once: wait for the next run. Twice in a row: it needs more time or less work, so change the workflow. |
| failed | Read the red step. A network error: press "Re-run failed jobs". A Python error: it is ours, fix it. |
| has not started for ... | Open the workflow's page. If it is switched off, turn it on. If not, press "Run workflow". |
| has been running for ... | Cancel it. What it finished is already stored. |
| says success, but finished few of its sources | Search the log for `not accepted` (refresh) or `rc=1` (Loader). The same site in most lines: that site is down or slow, wait a day. Different sites: something of ours broke. |

### Refreshes that failed

The old copy stays in use, so answers are out of date but not wrong. It is tried again by itself, after a
longer wait each time.

| Reason | Do this |
|---|---|
| empty, shrank | Open the source's web page. If the list really is empty or shorter, add the source to `may_shrink` in `config/refresh.yaml`. If the page shows more than we read, the page changed: fix the source's config. |
| build not finished | The site is too slow for one run. It now waits in a second lane, so it no longer holds up the others. If it keeps failing, rebuild it by hand or give it a longer cadence. |
| blank (a filled column came back empty) | Our reading broke, or the source dropped the column. Compare one record with its web page. If the source really dropped it, name it under `may_blank` in `config/refresh.yaml`. |
| damaged (the files do not hold the rows they counted) | A write was cut off. Wait for the next try; twice in a row is a bug. |
| not started | The source could not be prepared. The refresh log names the error. |

### Row counts that fell more than 10%

Open the source's page. Fell to 0: the page moved or the site is down. Fell part way: the source may have
removed a year, or a filter changed. The stored rows are kept either way.

### Sources that stopped answering

| Cause | Do this |
|---|---|
| site error, no connection | Wait two days. |
| page is gone, page changed | Find the new page and correct the source's config. |
| site refuses us, CAPTCHA, robots.txt | Stop. Do not work around it (`docs/ops/robots_policy.md`). Ask the owner about a records request or another source. |
| file must be downloaded by hand | Download it into the folder its config names. |
| our check is broken | A bug in our code, not the site. Data may still be loading well. |
| held for the owner's ruling | Nothing. It waits for a decision. |

### Sources whose fields changed

"Added" is harmless. "Removed" matters: see whether the config reads the removed field, and if so point it at
the new one before the next refresh. A refresh that loses a column we fill is refused.

### Sources the nightly check had no time for

The check stops starting new ones after 90 minutes. A few: ignore. Many, several days running: raise
`--workers` in `nightly.yml`.

## Is this answer up to date?

`uv run python -m equity.watch recheck <claim>` and the watchlist report end with one line per source:

- `checked through DATE`: everything recorded up to that day has been read.
- `not checked since DATE`: nothing after that day has been read. A new lien would not show.
- `no read date on record`: we cannot tell when it was read. Treat it as not checked.
- `no mortgage or release records held here`: we do not collect that county's recorder at all.

If no source has been read since the date you asked about, the answer says "Not known". Before acting on a
lead, look up every "not checked" county on its own website.

## Why the watchlist is not on a schedule

Its results name people, and this repository's logs, issues and artifacts are public. It would
also need the 34 GB search index on every run, which is billed (about $3). It runs by itself
after each index build on the machine that builds the index, and writes to `data/derived/watch/`,
which git ignores. By hand: `uv run python -m equity.watch`.

## Never

- Delete or overwrite anything in storage to clear an alarm. Ask the owner first.
- Raise a limit in `config/alarms.yaml` to make an alarm go away.
- Paste an error, a log or a record into an issue: they can hold people's names.
