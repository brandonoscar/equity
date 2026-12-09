-- Leads per state and grade (counts only).
SELECT state, grade, count(*) AS leads,
       count(*) FILTER (WHERE coalesce(equity_behind_lien, net_equity_known) > 0) AS with_equity,
       sum(open_debt_amount) AS open_debt
FROM leads
GROUP BY state, grade
ORDER BY state, grade
