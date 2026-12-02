---
title: Top leads
---

The 200 best A/B leads per state with an open debt, ranked by **recoverable** = the smaller
of the open debt and the equity behind it. Every row is a lead to verify
(`equity.search --grade`, `equity.facts <lead_id>`), not a finding. Names real people: keep
this site local.

```sql state_list
select distinct state from equity.top_leads order by state
```

<Dropdown data={state_list} name=state value=state title="State" />

<Dropdown name=grade title="Grade">
  <DropdownOption valueLabel="A and B" value="%" />
  <DropdownOption valueLabel="A" value="A" />
  <DropdownOption valueLabel="B" value="B" />
</Dropdown>

```sql picked
select * from equity.top_leads
where state = '${inputs.state.value}' and grade like '${inputs.grade.value}'
order by recoverable desc nulls last
```

<DataTable data={picked} rows=25 search=true>
  <Column id=lead_id />
  <Column id=grade />
  <Column id=grade_rule />
  <Column id=debtor_name />
  <Column id=open_debt_amount fmt=usd0 />
  <Column id=recoverable fmt=usd0 />
  <Column id=equity_behind_lien fmt=usd0 />
  <Column id=net_equity_known fmt=usd0 />
  <Column id=parcel_value fmt=usd0 />
  <Column id=owned_parcels />
  <Column id=homestead_any />
  <Column id=deeds_after_debt />
  <Column id=first_debt_on />
</DataTable>
