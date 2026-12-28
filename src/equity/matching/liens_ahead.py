"""Liens ahead of each claim on the parcels it reaches, and the equity behind it (exact rules,
no AI).

Reads a match run's saved tables on one connection: claims, matches and value_estimates, and,
when the run had recorder sources, mortgage_status, debtor_summary (mortgages_checked) and
derived_fact. For a claim and each parcel an auto match links it to:

  liens ahead     every open claim of the run auto-matched to the same parcel (is_claim, no
                  release found, kind not restricted), and every open mortgage on the parcel's
                  own lot (mortgage_status 'open'; a condominium unit's mortgage on its billing
                  lot is left out: the run does not keep which unit is the debtor's), dated on
                  or before the claim. A claim's date is claims.claim_on: a recorded lien's
                  recording date, a court judgment's entry date. The same day counts as ahead,
                  as the order within a day is not known. A claim with no date has nothing placed
                  ahead of it, and a lien with no date is never placed. Priority is date order
                  only: no statute moves a lien ahead (tax liens, superpriority), and a
                  purchase-money mortgage is not moved.
  same debt       a claim with the same stated amount, one of the same people and a creditor of
                  the same name is the same debt in a second record (a judgment and its
                  abstract): not counted ahead.
  amounts         each lien at its stated amount: a mortgage at the principal secured when it
                  was recorded, a claim at the amount its record states. No interest, payments
                  or payoff. A lien with no stated amount is listed, not subtracted. A claim
                  from a statistics source (`unstated`: config/intake_screens.yaml
                  statistics_sources, the FJC Integrated Database, whose figure is a code in
                  thousands and not the award) has no stated amount; its figure still counts
                  for the same-debt check.
  value           the parcel's value as a source gives it (value_estimates, appraised or
                  assessed, never adjusted): the latest tax year, an appraisal before an
                  assessment, then the higher value, then the first source id.
  looks unperfected  a lien ahead whose record in the run gives a reason it may not bind the
                  parcel or may have no one left to enforce it. Each reason is a fact the run
                  already states, and a lead to check, never a conclusion:
                    not_recorded_in_county  a court judgment that judgment_recorded_in_parcel_
                                            county says is not recorded in the parcel's county
                    lender_not_active       a mortgage whose lender's registry status does not
                                            start with 'active' (as search lender_not_active)
                    holder_not_active       a claim whose creditor of record's registry status
                                            is not 'active' (as search holder_not_active), when
                                            no assignment of it is loaded

Per claim, over its auto-matched parcels that have a value: equity_recorded is the sum of
their values less every lien ahead on them that states an amount, each lien once however many
of the parcels it reaches; equity_unperfected_removed leaves out the liens that look
unperfected on every one of those parcels. Both are NULL when no parcel has a value, or when
mortgages were not checked for a debtor the claim's matches name (debtor_summary
mortgages_checked: in a parcel's county the run's recorder sources tie no mortgages to parcels,
or only some of them, or the run had none): equity without mortgages is not equity. equity_est
(equity.py: the debtor's parcels less open mortgages) is not changed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from equity.matching.resolve import _view, kind_attributes

REASONS = ("holder_not_active", "lender_not_active", "not_recorded_in_county")
# Empty shapes for the run tables a run without recorder sources (or an older run) lacks.
EMPTY = {
    "mortgage_status": "SELECT NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS parcel_uid, "
                       "NULL::BOOLEAN AS via_unit, NULL::DATE AS recorded_on, "
                       "NULL::DOUBLE AS principal_amount, NULL::VARCHAR AS status WHERE false",
    "value_estimates": "SELECT NULL::VARCHAR AS parcel_uid, NULL::VARCHAR AS source_id, "
                       "NULL::INTEGER AS tax_year, NULL::VARCHAR AS basis, "
                       "NULL::DOUBLE AS value WHERE false",
}  # fmt: skip

SQL = """
CREATE OR REPLACE TEMP TABLE la_lots AS
SELECT DISTINCT instrument_uid AS claim_uid, parcel_uid FROM matches
WHERE decision = 'auto' AND parcel_uid IS NOT NULL;
CREATE OR REPLACE TEMP TABLE la_value AS
SELECT parcel_uid, CAST(value AS DOUBLE) AS value, basis, tax_year, source_id
FROM value_estimates
WHERE basis IN ('appraised', 'assessed') AND value IS NOT NULL
  AND parcel_uid IN (SELECT parcel_uid FROM la_lots)
QUALIFY row_number() OVER (PARTITION BY parcel_uid
                           ORDER BY tax_year DESC NULLS LAST, basis = 'appraised' DESC,
                                    value DESC, source_id) = 1;
CREATE OR REPLACE TEMP TABLE la_liens AS
SELECT DISTINCT c.claim_uid AS lien_uid, 'claim' AS lien_kind, c.debt_kind AS kind,
       c.claim_on AS lien_on,
       CASE WHEN {source} IN (SELECT source_id FROM la_unstated) THEN NULL
            ELSE CAST(c.amount AS DOUBLE) END AS amount,
       CAST(c.amount AS DOUBLE) AS figure,
       coalesce(c.creditor_names, []) AS holders, coalesce(c.person_ids, []) AS people,
       l.parcel_uid
FROM claims c JOIN la_lots l USING (claim_uid)
WHERE c.is_claim AND NOT coalesce(c.released, false)
  AND coalesce(c.debt_kind, '') NOT IN (SELECT kind FROM la_restricted)
UNION ALL
SELECT DISTINCT instrument_uid, 'mortgage', 'mortgage', recorded_on,
       CAST(principal_amount AS DOUBLE), CAST(principal_amount AS DOUBLE), [], [], parcel_uid
FROM mortgage_status
WHERE status = 'open' AND NOT coalesce(via_unit, false)
  AND parcel_uid IN (SELECT parcel_uid FROM la_lots);
CREATE OR REPLACE TEMP TABLE la_reason AS
SELECT subject_id AS lien_uid, related_id AS parcel_uid, 'not_recorded_in_county' AS reason
FROM derived_fact WHERE fact = 'judgment_recorded_in_parcel_county' AND value_bool = false
UNION
SELECT subject_id, NULL, 'lender_not_active' FROM derived_fact
WHERE fact = 'lender_registry_status' AND NOT starts_with(value_text, 'active')
UNION
SELECT subject_id, NULL, 'holder_not_active' FROM derived_fact
WHERE fact = 'holder_registry_status' AND value_text <> 'active'
  AND subject_id NOT IN (SELECT uid FROM la_assigned);
CREATE OR REPLACE TEMP TABLE liens_ahead AS
SELECT o.claim_uid, o.parcel_uid, x.lien_uid, x.lien_kind, x.kind, x.lien_on, x.amount,
       x.holders,
       coalesce((SELECT list(DISTINCT r.reason ORDER BY r.reason) FROM la_reason r
                 WHERE r.lien_uid = x.lien_uid
                   AND (r.parcel_uid IS NULL OR r.parcel_uid = o.parcel_uid)), [])
           AS unperfected
FROM la_lots o JOIN claims c ON c.claim_uid = o.claim_uid
JOIN la_liens x ON x.parcel_uid = o.parcel_uid AND x.lien_uid <> o.claim_uid
WHERE c.claim_on IS NOT NULL AND x.lien_on IS NOT NULL AND x.lien_on <= c.claim_on
  AND NOT (x.lien_kind = 'claim' AND coalesce(x.figure = CAST(c.amount AS DOUBLE), false)
           AND list_has_any(x.people, coalesce(c.person_ids, []))
           AND list_has_any(x.holders, coalesce(c.creditor_names, [])));
CREATE OR REPLACE TEMP TABLE la_checked AS
SELECT m.instrument_uid AS claim_uid, bool_and(coalesce(d.checked, false)) AS checked
FROM matches m LEFT JOIN ({checked}) d ON d.debtor_party_id = m.debtor_party_id
WHERE m.decision = 'auto' AND m.parcel_uid IS NOT NULL
GROUP BY m.instrument_uid;
CREATE OR REPLACE TEMP TABLE claim_equity AS
WITH v AS (
    SELECT o.claim_uid, count(*) AS parcels_valued, sum(v.value) AS value_total
    FROM la_lots o JOIN la_value v USING (parcel_uid) GROUP BY o.claim_uid
), a AS (
    SELECT claim_uid, lien_uid, any_value(amount) AS amount,
           bool_and(len(unperfected) > 0) AS unperfected
    FROM liens_ahead WHERE parcel_uid IN (SELECT parcel_uid FROM la_value)
    GROUP BY claim_uid, lien_uid
), s AS (
    SELECT claim_uid, count(*) AS liens_ahead,
           coalesce(sum(amount), 0) AS amount_ahead,
           count(*) FILTER (WHERE amount IS NULL) AS liens_no_amount,
           count(*) FILTER (WHERE unperfected) AS liens_unperfected,
           coalesce(sum(amount) FILTER (WHERE unperfected), 0) AS amount_unperfected
    FROM a GROUP BY claim_uid
)
SELECT v.claim_uid, v.parcels_valued, v.value_total,
       coalesce(s.liens_ahead, 0) AS liens_ahead, coalesce(s.amount_ahead, 0) AS amount_ahead,
       coalesce(s.liens_no_amount, 0) AS liens_no_amount,
       coalesce(s.liens_unperfected, 0) AS liens_unperfected,
       coalesce(s.amount_unperfected, 0) AS amount_unperfected,
       coalesce(k.checked, false) AS mortgages_checked,
       CASE WHEN k.checked THEN round(v.value_total - coalesce(s.amount_ahead, 0), 2) END
           AS equity_recorded,
       CASE WHEN k.checked
            THEN round(v.value_total - coalesce(s.amount_ahead, 0)
                       + coalesce(s.amount_unperfected, 0), 2) END
           AS equity_unperfected_removed
FROM v LEFT JOIN s USING (claim_uid) LEFT JOIN la_checked k USING (claim_uid);
CREATE OR REPLACE TEMP TABLE la_lender (instrument_uid VARCHAR, name VARCHAR);
"""

LENDER_SQL = """
INSERT INTO la_lender
SELECT DISTINCT ip.instrument_uid, p.raw_name FROM la_ip ip
JOIN la_party p ON p.party_id = ip.party_id
WHERE ip.role = 'lender' AND p.raw_name IS NOT NULL
  AND ip.instrument_uid IN (SELECT lien_uid FROM liens_ahead WHERE lien_kind = 'mortgage')
"""


def _has(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = ? AND temporary "
        "UNION ALL SELECT count(*) FROM duckdb_views() WHERE view_name = ?", [name, name]
    ).fetchall()  # fmt: skip
    return any(r[0] for r in row)


def build(
    con: duckdb.DuckDBPyConnection,
    assigned: set[str] | None = None,
    unstated: frozenset[str] = frozenset(),
) -> None:
    """`liens_ahead` (claim, parcel, lien) and `claim_equity` (per claim) from the run's
    tables on `con` (claims and matches required). `assigned`: claims with an assignment
    loaded, whose creditor of record's registry status is no reason. `unstated`: sources
    whose claims state no amount (statistics files)."""
    for name, empty in EMPTY.items():
        if not _has(con, name):
            con.execute(f"CREATE TEMP VIEW {name} AS {empty}")
    cols = {r[0] for r in con.execute("DESCRIBE debtor_summary").fetchall()}
    checked = "SELECT NULL::VARCHAR AS debtor_party_id, NULL::BOOLEAN AS checked"
    if "mortgages_checked" in cols:
        checked = "SELECT debtor_party_id, mortgages_checked AS checked FROM debtor_summary"
    claim_cols = {r[0] for r in con.execute("DESCRIBE claims").fetchall()}
    source = "c.source_id" if "source_id" in claim_cols else "NULL::VARCHAR"
    _attrs, restricted = kind_attributes()
    con.execute("CREATE OR REPLACE TEMP TABLE la_unstated (source_id VARCHAR)")
    if unstated:
        con.executemany("INSERT INTO la_unstated VALUES (?)", [[s] for s in sorted(unstated)])
    con.execute("CREATE OR REPLACE TEMP TABLE la_restricted (kind VARCHAR)")
    con.execute("CREATE OR REPLACE TEMP TABLE la_assigned (uid VARCHAR)")
    if restricted:
        con.executemany("INSERT INTO la_restricted VALUES (?)", [[k] for k in sorted(restricted)])
    if assigned:
        con.executemany("INSERT INTO la_assigned VALUES (?)", [[u] for u in sorted(assigned)])
    con.execute(SQL.format(checked=checked, source=source))


def lenders(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """The lenders the recorder `sources` name on the mortgages in `liens_ahead`."""
    if not sources:
        return
    _view(con, "la_ip", lake, sources, "instrument_party")
    _view(con, "la_party", lake, sources, "party")
    con.execute(LENDER_SQL)


def by_claim(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    """claim_uid -> {liens: [lien dicts, recorded order], values: [parcel values], and the
    claim_equity columns}. A lien ahead on several of the claim's parcels is one entry with
    every parcel it is ahead on."""
    out: dict[str, dict[str, Any]] = {}
    cur = con.execute("SELECT * FROM claim_equity")
    names = [d[0] for d in cur.description]
    for r in cur.fetchall():
        out[r[0]] = dict(zip(names, r, strict=True)) | {"liens": [], "values": []}
    liens = con.execute("""
        SELECT a.claim_uid, a.lien_uid, any_value(a.lien_kind), any_value(a.kind),
               any_value(a.lien_on), any_value(a.amount),
               list_sort(list_distinct(flatten(list(a.holders)) || coalesce(
                   (SELECT list(DISTINCT n.name) FROM la_lender n
                    WHERE n.instrument_uid = a.lien_uid), []))),
               list(DISTINCT a.parcel_uid ORDER BY a.parcel_uid),
               list_sort(list_distinct(flatten(list(a.unperfected)))),
               bool_and(len(a.unperfected) > 0)
        FROM liens_ahead a GROUP BY a.claim_uid, a.lien_uid
        ORDER BY a.claim_uid, any_value(a.lien_on), a.lien_uid""").fetchall()  # fmt: skip
    for uid, lien, kind, debt, on, amount, holders, parcels, reasons, every in liens:
        out.setdefault(uid, {"claim_uid": uid, "liens": [], "values": []})["liens"].append({
            "lien_uid": lien, "lien_kind": kind, "kind": debt, "lien_on": on,
            "amount": amount, "holders": holders, "parcels": parcels, "unperfected": reasons,
            "unperfected_everywhere": every})  # fmt: skip
    values = con.execute("""
        SELECT o.claim_uid, o.parcel_uid, v.value, v.basis, v.tax_year, v.source_id
        FROM la_lots o JOIN la_value v USING (parcel_uid)
        ORDER BY o.claim_uid, o.parcel_uid""").fetchall()  # fmt: skip
    for uid, parcel, value, basis, year, source in values:
        if uid in out:
            out[uid]["values"].append({"parcel_uid": parcel, "value": value, "basis": basis,
                                       "tax_year": year, "source_id": source})  # fmt: skip
    return out


def money(v: float | None) -> str:
    return "amount not stated" if v is None else f"{v:.2f}"


def describe(lien: dict[str, Any]) -> str:
    """One lien ahead as the intake's Liens ahead column lists it: date, type, holder, stated
    amount, the parcels, the reasons it looks unperfected, and its ref."""
    holder = ", ".join(lien["holders"]) or (
        "lender not named" if lien["lien_kind"] == "mortgage" else "creditor not named"
    )
    text = (f"{lien['lien_on']} {lien['kind'] or lien['lien_kind']} {holder} "
            f"{money(lien['amount'])} on {', '.join(lien['parcels'])}")  # fmt: skip
    if lien["unperfected"]:
        text += f" (looks unperfected: {', '.join(lien['unperfected'])})"
    return f"{text} [{lien['lien_uid']}]"


def basis(e: dict[str, Any]) -> str:
    """How a claim's estimate was made: each parcel's value and its source, the liens
    subtracted, and the second estimate with the liens that look unperfected removed."""
    vals = "; ".join(f"{v['parcel_uid']} {v['value']:.2f} {v['basis']} "
                     f"{v['tax_year'] or 'tax year not stated'} "
                     f"{v['source_id'] or 'source not named'}" for v in e["values"])  # fmt: skip
    if not e["values"]:
        return "no parcel value loaded: no estimate"
    if not e.get("mortgages_checked"):
        return (f"value {vals}; mortgages not checked in every county of the debtor's parcels "
                "(no recorder index loaded, or not all its mortgages are tied to parcels): "
                "no estimate")  # fmt: skip
    text = (f"value {vals}; less {e['liens_ahead']} liens ahead in recorded order at their "
            f"stated amounts ({money(e['amount_ahead'])}; no interest added)")  # fmt: skip
    if e["liens_no_amount"]:
        text += f"; {e['liens_no_amount']} with no stated amount not subtracted"
    if e["liens_unperfected"]:
        text += (f"; with the {e['liens_unperfected']} that look unperfected removed: "
                 f"{e['equity_unperfected_removed']:.2f}")  # fmt: skip
    return text + "; whole parcels, not the debtor's share; homestead not subtracted"
