-- Sources in the index per state (counts only).
SELECT state, count(*) AS sources FROM sources GROUP BY state ORDER BY sources DESC
