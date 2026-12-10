# County records coverage

For every US county (50 states and DC, 3,143 counties from `src/equity/data/county_fips_2020.csv`):
how many deeds, mortgages and civil judgments the search index holds, and where the county's own
source for each is.

```bash
uv run python -m equity.county_records --refresh          # count the index (1-2 minutes, cached)
uv run python -m equity.county_records --json OUT.json    # one row per county
uv run python -m equity.county_records --next             # next state to research, with its counties
uv run python -m equity.county_records --check            # validate the research files
```

## Index counts

`--refresh` counts `instruments` by `doc_type` (deeds: `DEED`; mortgages: `MORTGAGE`,
`DEED_OF_TRUST`; judgments: `JUDGMENT_LIEN`, `ABSTRACT_OF_JUDGMENT`, `EXECUTION`) plus case-based
judgments in `court_judgments`, per source. A source id names its county (`fl.hernando.or`) or a
city mapped to its county (`il.chicago` is Cook, `ny.nyc` is the five boroughs). Statewide and
federal sources (`md.sdat`, `il.ptax`, `us.fjc`) are counted per state, not per county.

## Research files

`config/county_record_sources/<ST>.yaml`, one state at a time. Each entry is a fact about a
source, checked on a date: its name, URL, how it is reached and what it offers. A statewide
source covers every county unless a county entry overrides it.

| access | meaning | phase |
|---|---|---|
| `free_bulk` | a download or API with every record, no login | 1 |
| `free_search` | a public search page, one name or document at a time | 2 |
| `request` | a public-records request | 2 |
| `login` | free, but needs an account | 2 |
| `paid` | a fee or subscription | 3 |
| `none_found` | nothing online found on the checked date | - |

Phases follow the owner's sourcing order: free sources first, then scraping, requests and logins,
then paid data. A source behind a login, a fee or a captcha is recorded and not used until the
owner moves to that phase. A site that blocks automated access is noted and not tried another way.
