---
title: Equity search index
---

Counts from the local search index (`data/search_index.duckdb`). Leads are names on a debt
that also own property in the same state, graded A/B/C by the matcher's rules
(`equity.search --grade`). Values are gross unless `equity_behind_lien` or
`net_equity_known` is shown: senior debt is unknown where a county has no recorder data.

```sql states
select state, sum(leads) as leads, sum(with_equity) as with_equity
from equity.lead_counts group by state order by leads desc
```

<BarChart data={states} x=state y=leads title="Leads per state" />

```sql grades
select * from equity.lead_counts order by state, grade
```

<DataTable data={grades} rows=50 />

```sql coverage
select * from equity.coverage
```

<DataTable data={coverage} rows=60 title="Indexed sources per state" />

See [Top leads](/leads) for the ranked list.
