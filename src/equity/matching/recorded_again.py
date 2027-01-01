"""Mark a loan a county recorded twice, so the index counts it once (exact rules, no AI).

Most counties print a signing date, or cite the paper a second recording repeats, and
equity.matching.same_debt reads those. The sources under `recorded_again` in
config/payoff_links.yaml print neither. For them same_debt.recorded_again decides, and its answer
is stored as instrument_refs rows of ref_type 'recorded_again', from the later paper to the
earlier one. The rule wrote them; the recorder's index does not say so. No paper is removed.

Who reads them: v_parcel_equity counts the first recording only, and the lien stack groups the
papers as one debt. It runs after payoff_links.apply_to_index, since a paid loan is left out: where
two payoffs close the two papers, a question about a past date counts both, as it did before this
rule. payoff_links.close_repeats runs next and closes both papers with one payoff.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import yaml

from equity.matching import same_debt
from equity.matching.payoff_links import CONFIG, WORDS_MACRO
from equity.matching.release_links import suffix_sql, usable_name

REF = "recorded_again"
# The mortgages on every lot set that has two open ones of the same amount.
PAPERS_SQL = """
WITH loan AS (
    SELECT i.instrument_uid, i.recorded_on, i.amount, i.executed_on,
           (SELECT list_sort(list(DISTINCT x.parcel_uid)) FROM instrument_parcels x
            WHERE x.source_id = i.source_id AND x.instrument_uid = i.instrument_uid
              AND x.parcel_uid IS NOT NULL) AS lots,
           EXISTS (FROM instrument_refs r WHERE r.source_id = i.source_id
                   AND r.to_uid = i.instrument_uid
                   AND r.ref_type IN ('releases', 'satisfies_judgment')) AS paid
    FROM instruments i
    WHERE i.source_id = $sid AND i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST') AND i.amount > 0
), twice AS (
    SELECT DISTINCT lots FROM loan WHERE NOT paid AND len(lots) > 0
    GROUP BY lots, amount HAVING count(*) > 1
)
SELECT t.instrument_uid, t.recorded_on, t.amount, t.executed_on, t.paid, t.lots,
       list(DISTINCT n.name_key) FILTER (WHERE p.role = 'borrower') AS borrowers,
       list(DISTINCT n.name_key) FILTER (WHERE p.role = 'lender') AS lenders,
       list(DISTINCT {suffix}) FILTER (WHERE p.role = 'borrower') AS suffixes
FROM loan t JOIN twice USING (lots)
JOIN instrument_parties p ON p.source_id = $sid AND p.instrument_uid = t.instrument_uid
JOIN names n ON n.source_id = $sid AND n.party_id = p.party_id AND {usable}
WHERE p.role IN ('borrower', 'lender')
GROUP BY ALL ORDER BY t.instrument_uid
""".replace("{suffix}", suffix_sql("n.raw_name")).replace(
    "{usable}", usable_name("n.name_key", "p.role")
)


def load_sources(path: Path = CONFIG) -> list[str]:
    """The sources the rule is on for."""
    raw = (yaml.safe_load(path.read_text()) or {}).get(REF) or []
    if not isinstance(raw, list) or not all(isinstance(s, str) for s in raw):
        raise ValueError(f"{REF} lists source ids")
    return raw


def apply_to_index(
    con: duckdb.DuckDBPyConnection, sources: list[str] | None = None
) -> dict[str, int]:
    """Write the rows anew for every source the rule is on for: {source: papers marked}. A source
    taken out of the config loses its rows."""
    done: dict[str, int] = {}
    con.execute(WORDS_MACRO)
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM instrument_refs WHERE ref_type = ?", [REF])
        for sid in load_sources() if sources is None else sources:
            rows = con.execute(PAPERS_SQL, {"sid": sid}).fetchall()
            papers = [
                same_debt.Paper(
                    uid=uid,
                    kind="mortgage",
                    on=on,
                    amount=float(amount),
                    signed_on=signed,
                    released=paid,
                    lots=frozenset(lots),
                    debtors=frozenset(owe or ()),
                    creditors=frozenset(lend or ()),
                    suffix=" ".join(sorted(filter(None, suffixes or ()))),
                )
                for uid, on, amount, signed, paid, lots, owe, lend, suffixes in rows
            ]
            refs = same_debt.recorded_again(papers)
            if refs:
                con.executemany("INSERT INTO instrument_refs (source_id, from_uid, to_uid, "
                                "ref_type) VALUES (?, ?, ?, ?)",
                                [[sid, *r] for r in refs])  # fmt: skip
                done[sid] = len(refs)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return done
