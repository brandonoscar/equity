# Weekly sync

What to do when something breaks: [runbook.md](runbook.md).

Every source runs on GitHub Actions with no one in the loop. All of them need the
repository secret `SUPABASE_SECRET_KEY` (object storage); without it they do nothing.

| Step | Workflow | When | What it does |
|---|---|---|---|
| First load | `lake.yml` | every 6 hours | Builds every source not yet in the lake: parcel, zoning and lien-config sources, and every source a match run reads (`equity.lake.parcel_sources`). A new adapter wired into a run is picked up without listing it anywhere else. Also the county recorder and docket backfills listed in `config/hosted_recorders.yaml`, many sites to a job; one whose site refuses us gets `_stopped.json` and waits for the owner. A part that fails is left for the next run while the others load; the job then stores what loaded and ends red, naming each failed source, the error's type and our line of code (`equity.build_report`). |
| Refresh | `refresh.yml` | every 6 hours, acting on what is due | Re-fetches each source on its `config/refresh.yaml` rule: court RSS feeds on every run, sale listings daily (dated snapshots), debt and delinquent-tax lists weekly. A due ArcGIS or Socrata source whose published edit marker has not moved since its last build is carried instead of downloaded again (change gate, below). |
| Match | `match.yml` | Mondays 10:13 UTC (or by hand) | Runs the debtor-to-owner matcher for every `STATES` key, in 8 lanes, 4 at a time, so files that states share are downloaded once per lane (`equity.match_lanes`), and uploads the results to storage under `derived/<state>/`. Only counts reach the job summary. |
| Health | `nightly.yml` | daily | Checks every adapter's source, hosts side by side, and stores the day's row counts and fields. |
| Alarms | `alarms.yml` | after each job, and every 6 hours | Keeps one issue with everything that is wrong (`equity.alarms`). |

Two tests keep new sources from falling out of the sync (`tests/test_refresh.py`): every debtor
source a match run reads must have a refresh rule (or be listed as loaded once on purpose:
recorder indexes, closed past-year lists), and the hosted loader must build every source a
match run reads.

Adding a source: write its config or adapter, wire it into a run in
`src/equity/matching/resolve.py` and `config/debt_kinds.yaml`, and make sure a
`config/refresh.yaml` rule covers it (most names match the existing patterns: `*delinquent*`,
`*tax_*`, `*.sheriff_sales`, `*judgments`, ...). The next lake run loads it, the refresh keeps
it current, and the Monday match uses it.

Not automatic: paid sources (PACER), sources that need a key or account not yet given, and
anything held for an owner decision (docs/sources/blocked-alternatives.md).

Blocked hosts: `nightly.yml` also runs `equity.recheck`, which probes each host in
`config/rechecks.yaml` (proxy refusals, maintenance, unreachable robots.txt) under the robots
rule and lists court RSS feeds with no entries, into `data/health/rechecks/<day>.json`. A host
that answers is a prompt to add or refresh its source by hand; take it off the list once its
source loads.

## A bad reload never replaces good data

A refreshed source is held locally until `equity.refresh finish` accepts its new build; until then
`lake_sync push` stores nothing of it and the last good build stays in use. Refused: a build that
was cut off or failed, one whose main table (or any other of 50 rows or more) came back empty, and
a `rebuild` source where such a table has fewer than half its rows. Each is a warning in the run and is tried again after 5, 10, 20... hours, up
to its own cadence. The nightly health check alerts (`refresh_refused`) on an empty or much
smaller build at once, and on any other failure after three tries running. If the smaller build
is right, add the source to `may_shrink` in `config/refresh.yaml`. Sale lists may shrink freely;
an empty one is believed after three empty reads over two days.

A source that needs longer than one run (75 minutes) to rebuild keeps its old build and keeps
alerting: rebuild it by hand, or change its rule.

## Polled feeds

A polled feed (mode `append`) stores each poll as a new part and drops the rows an earlier part
holds. `equity.refresh pull` does not download the old parts for that: `<source>/_known/` keeps
only the columns the comparison needs, one small file per fact table (`equity.poll_index`). The
first run after a source gains the index reads its old parts once to make it. A source that
cannot be pulled or prepared is logged as a warning and skipped, and is due again on the next
run; a run that refreshes nothing fails. A push stores a part's data before the state that calls
the part finished, and compares content (MD5), not size, so it can be cut off at any point.

## Change gate

Before a due source is rebuilt, `equity.refresh gate` reads one metadata document per layer or
dataset it declares (`Adapter.change_targets()`): the ArcGIS layer's
`editingInfo.dataLastEditDate`, or the Socrata view's `rowsUpdatedAt`. If every marker equals
the one stored with its last completed build (`_change_marker.json`, synced with the lake
state), the refresh is recorded as unchanged (`"unchanged": true` in `_refreshed.json` and the
day's snapshot) and, for a listing, the latest earlier listing copy becomes that day's copy.
Anything else builds: a moved marker, a marker that cannot be read, no stored marker yet, a
last full build 28 days old or more (a backstop for a publisher that replaces data without
moving its marker), or a source with no targets (HTML, PDF, file, RSS and CKAN sources; configs with `past_due_days`,
whose rows depend on the day they are read; configs with `enrich`, which read a second table;
configs held for `terms_approved`). Markers are read before the build and stored only after
it completes, so an edit made during a build is caught on the next check.

## Alerts

Three optional repository secrets turn the refresh into a push feed (`equity.notify`). Without
them nothing is sent.

| Secret | What it gets |
|---|---|
| `EQUITY_NOTIFY_URL` | After the daily listing snapshots: each sale list whose listings appeared or dropped, as source id and counts. An ntfy topic URL (`https://ntfy.sh/<hard-to-guess topic>`, or a self-hosted ntfy) gets plain text; any other URL gets a JSON POST (`EQUITY_NOTIFY_FORMAT=ntfy` or `json` in the environment overrides that). |
| `EQUITY_NOTIFY_TOKEN` | Optional bearer token for that URL (a protected ntfy topic, an authenticated webhook). |
| `EQUITY_HEALTHCHECK_URL` | A Healthchecks ping URL (healthchecks.io or self-hosted): `start` when a run begins, `success` or `fail` when it ends. Set the check's period to 2 hours so a stalled schedule raises an alert. |

`equity.watch` sends its own alert after each watchlist check when `EQUITY_NOTIFY_URL` is set in
the shell that runs it: per changed entry, its position in the watchlist (entries the `auto`
block adds for open claims come after the hand-written ones), its kind (name, ref, parcel) and
the counts of new and gone items. No alert carries a name, an address, a label or
a watched entry's key; each send is written to the action log (host and counts). A public ntfy
topic can be read by anyone who guesses its name: use a long random topic, a token, or a
self-hosted server.

Test a setup by hand:

    EQUITY_HEALTHCHECK_URL=... uv run python -m equity.notify ping success
    EQUITY_NOTIFY_URL=... uv run python -m equity.notify listings --day 2026-12-14
