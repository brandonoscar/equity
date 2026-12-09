-- The best A/B leads per state: the stored, ranked leads table (equity.search_index), with
-- restricted debt kinds left out. Names real people: the built site stays local.
SELECT lead_id, state, grade, grade_rule, debtor_name, open_debts, open_debt_amount,
       doc_types, first_debt_on, owned_parcels, parcel_value, value_tax_year,
       net_equity_known, equity_behind_lien,
       least(open_debt_amount, coalesce(equity_behind_lien, net_equity_known)) AS recoverable,
       homestead_any, owner_occupied_any, deeds_after_debt, matcher_bankruptcy,
       same_name_bankruptcies
FROM leads
WHERE grade IN ('A', 'B') AND open_debt_amount > 0
  AND NOT list_has_any(list_transform(debtor_refs, lambda r: split_part(r, ':', 1)),
                       (SELECT coalesce(list(source_id), []) FROM restricted_sources))
QUALIFY row_number() OVER (PARTITION BY state ORDER BY recoverable DESC NULLS LAST,
                                                      open_debt_amount DESC) <= 200
ORDER BY state, recoverable DESC NULLS LAST
