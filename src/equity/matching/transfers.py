"""Transfers after a debt: a debtor conveying property away once the judgment or lien exists,
and the company that received it when the debtor runs it (a nominee LLC).

Runs after equity.matching.resolve has built `debtors` and `matches` (and, when the run has
registries, after equity.matching.entities has built `company_people` and `biz_key_id`).
Deed sources are the state's recorder or sales files with DEED instruments and their
grantor/grantee parties (ACRIS, Philadelphia RTT, Florida official records, Illinois PTAX-203,
the Cook Assessor sales, Maryland SDAT transfers).

A deed's party strings are split first ("JOHN DOE AND JANE DOE", "JOHN DOE TRUSTEE", "DBA"),
each name a party of the deed. A deed is flagged when one of its grantors is an open debt's
debtor (same person name_key of two or more words, or same organization name) and it was
recorded after the debt:

  on_matched_parcel  the deed's parcel is one the debtor is auto-matched to           -> auto
  same_county        the parcel is in the debt's county (no parcel match)              -> review
  nominal            consideration missing or at most rules.yaml
                     transfer_flags.nominal_consideration_max (a gift, a quitclaim, or a price
                     kept off the record); NULL while that threshold is not set (Brandon's
                     decision: code never substitutes a default)
  grantee_org        a grantee is an organization
  grantee_same_name  a grantee has the debtor's own name (to a trust or a new entity form)
  nominee_llc        a grantee organization's registry lists a role holder with the debtor's
                     name (member, manager, officer, agent): the debtor still controls it
  before_petition    the debtor (bankruptcy_flags: a name match, review) filed a bankruptcy
                     petition days_before_petition days after the deed, at most rules.yaml
                     transfer_flags.petition_lookback_days (11 U.S.C. 548(a)(1) reaches back
                     two years, 730 days; the owner sets the number). NULL while that setting
                     is unset or the run loads no bankruptcy source; false when no petition of
                     the debtor was filed on or after the deed

These are leads for a fraudulent-transfer review (e.g. the Uniform Voidable Transactions
Act's badges of fraud), not findings: names alone are matched, and a sale may be genuine.

Superseded: the labels here (nominal, grantee_org, nominee_llc, the auto/review decision) are
opinions under the owner's rule of 2026-12-01 (docs/definitions.md). The objective facts are
derived from the same rows (deed_inst, deed_party, deed_lot) by equity.matching.derived_facts
(deed_days_after_judgment, deed_consideration, grantor_holds_grantee_registry_role, ...), and
the screens are saved searches (config/searches/transfer_to_related_party.yaml). This output
stays until its readers (equity.rules.score, matching.graph) move to those.

A sale before the debt (sold_before_debt): a deed out by the debtor, recorded on or before the
debt's date, on a parcel the run still matches the debtor to. The owner roll the match read is
older than that deed, so the debtor may no longer have owned the parcel when the debt arose (a
judgment lien reaches only what the debtor owns). The match and its grade are kept as they are:
this table is the warning beside it, and lowering the grade is the owner's question. A deed
the debtor is also a grantee of (to a spouse, a trust, a new form) is kept with
grantee_same_name true: an interest may remain. Left out: a match whose owner evidence (a
mortgage or record naming the debtor, owner_seen_on) is newer than the deed, and a parcel
bought back (a later deed names the debtor as grantee) on or before the debt; a buy-back after
the debt keeps the row with bought_back_on, the day a lien could first reach the parcel. A JR
is not an SR, here and in transfer_flags (suffix_conflict, as the matcher rules).

Outputs (Parquet in the state's derived folder, git-ignored: they name people):
  transfer_flags  debtor, debt (instrument, date), deed (instrument, date, source, price),
                  parcel, grantees, the flags above, rule and decision; and the facts the
                  before_petition badge reads: days_before_petition (the earliest petition of
                  the debtor filed on or after the deed: its filed_on minus the deed's
                  recording date, as derived_facts' deed_days_before_petition counts it) and
                  petition_case_uid (that case; the lower case_uid on a tie)
  sold_before_debt  debtor, debt (instrument, date), deed (instrument, date, source, price),
                  parcel, grantees, grantee_same_name, days_before_debt (the debt's date
                  minus the deed's; 0 on the same day, whose order the records do not give),
                  bought_back_on, and the match it warns about (match_rule_id,
                  match_decision, owner_seen_on); one row per debtor, debt, deed and parcel
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity.config import _load
from equity.matching.resolve import _view, name_variant_table


def nominal_max(config_dir: Path | None = None) -> float | None:
    """rules.yaml transfer_flags.nominal_consideration_max, or None while it is unset."""
    value = (_load("rules.yaml", config_dir).get("transfer_flags") or {}).get(
        "nominal_consideration_max"
    )
    return None if value is None else float(value)


def petition_lookback_days(config_dir: Path | None = None) -> int | None:
    """rules.yaml transfer_flags.petition_lookback_days, or None while it is unset (absent
    counts as unset: code never substitutes a default)."""
    value = (_load("rules.yaml", config_dir).get("transfer_flags") or {}).get(
        "petition_lookback_days"
    )
    return None if value is None else int(value)


SQL = """
CREATE TEMP TABLE deed_inst AS
SELECT DISTINCT instrument_uid, source_id, recorded_on, consideration
FROM t_inst WHERE doc_type = 'DEED' AND recorded_on IS NOT NULL;
CREATE TEMP TABLE deed_party AS
SELECT DISTINCT ip.instrument_uid, ip.role, p.raw_name, p.party_kind, p.org_name_norm,
       name_key(p.raw_name) AS name_key, suffix_key(p.raw_name) AS suffix_key
FROM t_ip ip JOIN t_party p USING (party_id)
WHERE ip.instrument_uid IN (SELECT instrument_uid FROM deed_inst)
  AND ip.role IN ('grantor', 'grantee');
CREATE TEMP TABLE deed_lot AS
SELECT DISTINCT instrument_uid, parcel_uid FROM t_lot
WHERE instrument_uid IN (SELECT instrument_uid FROM deed_inst);
CREATE TEMP TABLE open_debt AS
SELECT DISTINCT party_id, instrument_uid AS debt_uid, recorded_on AS debt_on, name_key,
       suffix_key, party_kind, org_name_norm, county
FROM debtors
WHERE NOT released AND doc_type <> 'LIS_PENDENS' AND recorded_on IS NOT NULL
  AND NOT starts_with(party_id, 'owner-of:');
CREATE TEMP TABLE transfer_hits AS
-- One equality join per kind of name: an OR of the two would compare every debtor with every
-- grantor.
SELECT o.party_id, o.debt_uid, o.debt_on, o.name_key, o.county, g.instrument_uid AS deed_uid,
       o.party_kind, o.org_name_norm
FROM open_debt o JOIN deed_party g ON g.name_key = o.name_key
WHERE g.role = 'grantor' AND o.party_kind <> 'org' AND coalesce(g.party_kind, '') <> 'org'
  AND name_words(o.name_key) >= 2
  AND NOT suffix_conflict(coalesce(o.suffix_key, ''), coalesce(g.suffix_key, ''))
UNION
SELECT o.party_id, o.debt_uid, o.debt_on, o.name_key, o.county, g.instrument_uid,
       o.party_kind, o.org_name_norm
FROM open_debt o JOIN deed_party g ON g.org_name_norm = o.org_name_norm
WHERE g.role = 'grantor' AND o.party_kind = 'org' AND g.party_kind = 'org'
  AND coalesce(o.org_name_norm, '') <> '';
CREATE TEMP TABLE grantee_summary AS
SELECT instrument_uid, list(DISTINCT raw_name ORDER BY raw_name) AS grantees,
       bool_or(party_kind = 'org') AS grantee_org,
       list(DISTINCT org_name_norm) FILTER (WHERE party_kind = 'org'
                                            AND coalesce(org_name_norm, '') <> '') AS orgs,
       list(DISTINCT name_key) AS name_keys
FROM deed_party WHERE role = 'grantee' GROUP BY instrument_uid;
CREATE TEMP TABLE transfer_flags AS
SELECT h.party_id AS debtor_party_id, h.debt_uid, h.debt_on, h.deed_uid,
       i.recorded_on AS deed_on, i.source_id AS deed_source, i.consideration, l.parcel_uid,
       coalesce(g.grantees, []) AS grantees,
       {nominal} AS nominal,
       coalesce(g.grantee_org, false) AS grantee_org,
       coalesce(list_contains(g.name_keys, h.name_key), false) AS grantee_same_name,
       false AS nominee_llc, NULL::VARCHAR AS nominee_sos_id,
       NULL::INTEGER AS days_before_petition, NULL::VARCHAR AS petition_case_uid,
       NULL::BOOLEAN AS before_petition,
       m.debtor_party_id IS NOT NULL AS on_matched_parcel,
       CASE WHEN m.debtor_party_id IS NOT NULL THEN 'on_matched_parcel'
            ELSE 'same_county' END AS rule_id,
       CASE WHEN m.debtor_party_id IS NOT NULL THEN 'auto' ELSE 'review' END AS decision
FROM transfer_hits h
JOIN deed_inst i ON i.instrument_uid = h.deed_uid AND i.recorded_on > h.debt_on
JOIN deed_lot l ON l.instrument_uid = h.deed_uid
LEFT JOIN grantee_summary g ON g.instrument_uid = h.deed_uid
LEFT JOIN (SELECT DISTINCT debtor_party_id, parcel_uid FROM matches WHERE decision = 'auto') m
       ON m.debtor_party_id = h.party_id AND m.parcel_uid = l.parcel_uid
WHERE m.debtor_party_id IS NOT NULL
   OR (h.county IS NOT NULL AND left(l.parcel_uid, 5) = h.county);
-- A joint debt splits into a row per name: one row per debtor, debt, deed and parcel.
CREATE OR REPLACE TEMP TABLE transfer_flags AS
SELECT * REPLACE (bool_or(grantee_same_name) AS grantee_same_name)
FROM transfer_flags GROUP BY ALL;
"""

DEED_VARIANT_SQL = """
INSERT INTO deed_party
SELECT DISTINCT g.instrument_uid, g.role, g.raw_name, v.party_kind, v.org_name_norm,
       name_key(v.variant), suffix_key(v.variant)
FROM deed_party g JOIN deed_name_variant v ON v.raw_name = g.raw_name
WHERE v.party_kind = 'org' OR name_words(name_key(v.variant)) >= 2;
"""

# A grantee company whose registry entry lists the debtor's name as a role holder.
NOMINEE_SQL = """
CREATE TEMP TABLE nominee AS
SELECT DISTINCT f.debtor_party_id, f.deed_uid, b.sos_id
FROM transfer_flags f
JOIN debtors d ON d.party_id = f.debtor_party_id
JOIN (SELECT instrument_uid, unnest(orgs) AS org FROM grantee_summary) g
  ON g.instrument_uid = f.deed_uid
JOIN biz_key_id k ON k.org_key = g.org
JOIN biz b ON b.sos_id = k.sos_id
JOIN company_people c ON c.sos_id = b.sos_id AND c.name_key = d.name_key
WHERE d.party_kind <> 'org' AND name_words(d.name_key) >= 2;
UPDATE transfer_flags SET nominee_llc = true, nominee_sos_id = n.sos_id
FROM (SELECT debtor_party_id, deed_uid, min(sos_id) AS sos_id FROM nominee GROUP BY ALL) n
WHERE n.debtor_party_id = transfer_flags.debtor_party_id
  AND n.deed_uid = transfer_flags.deed_uid;
"""

# The debtor's earliest bankruptcy petition (equity.matching.bankruptcy, run first) filed on or
# after each flagged deed; the badge compares its distance with the owner's setting.
PETITION_SQL = """
CREATE TEMP TABLE petition_after_deed AS
SELECT f.debtor_party_id, f.deed_uid,
       min(date_diff('day', f.deed_on, b.filed_on)) AS days,
       first(b.case_uid ORDER BY date_diff('day', f.deed_on, b.filed_on), b.case_uid)
           AS case_uid
FROM (SELECT DISTINCT debtor_party_id, deed_uid, deed_on FROM transfer_flags) f
JOIN bankruptcy_flags b ON b.debtor_party_id = f.debtor_party_id
WHERE b.filed_on IS NOT NULL AND b.filed_on >= f.deed_on
GROUP BY f.debtor_party_id, f.deed_uid;
UPDATE transfer_flags SET days_before_petition = p.days, petition_case_uid = p.case_uid
FROM petition_after_deed p
WHERE p.debtor_party_id = transfer_flags.debtor_party_id
  AND p.deed_uid = transfer_flags.deed_uid;
UPDATE transfer_flags SET before_petition = {before_petition};
"""


# Deeds out by the debtor recorded on or before the debt, on a parcel the debtor is matched to,
# when the match's owner evidence is not newer than the deed. back: the debtor's latest deed
# in to each such parcel (a person by name, an organization by its normalized name), computed
# once per name and parcel. A buy-back on or before the debt drops the row; one after it keeps
# the row with bought_back_on (a lien reaches the parcel only from that day).
SOLD_BEFORE_SQL = """
CREATE TEMP TABLE sold_before_debt AS
WITH m AS (
    SELECT debtor_party_id, parcel_uid,
           CASE WHEN bool_or(decision = 'auto') THEN 'auto' ELSE 'review' END AS match_decision,
           coalesce(min(rule_id) FILTER (WHERE decision = 'auto'), min(rule_id))
               AS match_rule_id,
           max(owner_seen_on) AS owner_seen_on
    FROM matches WHERE decision IN ('auto', 'review') GROUP BY ALL),
grantee_in AS (
    SELECT CASE WHEN b.party_kind = 'org' THEN 'org:' || b.org_name_norm
                ELSE 'person:' || b.name_key END AS who,
           bl.parcel_uid, bi.recorded_on
    FROM deed_party b
    JOIN deed_lot bl ON bl.instrument_uid = b.instrument_uid
    JOIN deed_inst bi ON bi.instrument_uid = b.instrument_uid
    WHERE b.role = 'grantee'
      AND (b.name_key IN (SELECT name_key FROM transfer_hits)
           OR b.org_name_norm IN (SELECT org_name_norm FROM transfer_hits))),
hit AS (
    SELECT h.*, CASE WHEN h.party_kind = 'org' THEN 'org:' || h.org_name_norm
                     ELSE 'person:' || h.name_key END AS who,
           i.recorded_on AS deed_on, i.source_id AS deed_source, i.consideration, l.parcel_uid
    FROM transfer_hits h
    JOIN deed_inst i ON i.instrument_uid = h.deed_uid AND i.recorded_on <= h.debt_on
    JOIN deed_lot l ON l.instrument_uid = h.deed_uid)
SELECT h.party_id AS debtor_party_id, h.debt_uid, h.debt_on, h.deed_uid, h.deed_on,
       h.deed_source, h.consideration, h.parcel_uid,
       coalesce(any_value(g.grantees), []) AS grantees,
       bool_or(coalesce(list_contains(g.name_keys, h.name_key), false)) AS grantee_same_name,
       date_diff('day', h.deed_on, h.debt_on) AS days_before_debt,
       min(b.recorded_on) FILTER (WHERE b.recorded_on > h.debt_on) AS bought_back_on,
       any_value(m.match_rule_id) AS match_rule_id,
       any_value(m.match_decision) AS match_decision,
       any_value(m.owner_seen_on) AS owner_seen_on
FROM hit h
JOIN m ON m.debtor_party_id = h.party_id AND m.parcel_uid = h.parcel_uid
LEFT JOIN grantee_summary g ON g.instrument_uid = h.deed_uid
LEFT JOIN grantee_in b
       ON b.who = h.who AND b.parcel_uid = h.parcel_uid AND b.recorded_on > h.deed_on
WHERE m.owner_seen_on IS NULL OR m.owner_seen_on <= h.deed_on
GROUP BY ALL
HAVING NOT coalesce(bool_or(b.recorded_on <= h.debt_on), false);
"""


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [table]
    ).fetchone()
    return bool(row and row[0])


def compute(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    _view(con, "t_inst", lake, sources, "instrument")
    _view(con, "t_ip", lake, sources, "instrument_party")
    _view(con, "t_party", lake, sources, "party")
    _view(con, "t_lot", lake, sources, "instrument_parcel")
    limit = nominal_max()
    nominal = "NULL::BOOLEAN" if limit is None else f"coalesce(i.consideration, 0) <= {limit!r}"
    sql = SQL.format(nominal=nominal)
    parties, rest = sql.split("CREATE TEMP TABLE deed_lot", 1)
    con.execute(parties)
    # Deeds print several grantors or grantees, trusts and aliases in one string ("JOHN DOE
    # AND JANE DOE", "JOHN DOE TRUSTEE"): each name is a party of the deed.
    name_variant_table(con, "deed_name_variant", "SELECT raw_name FROM deed_party")
    con.execute(DEED_VARIANT_SQL)
    con.execute("CREATE TEMP TABLE deed_lot" + rest)
    if _has(con, "company_people") and _has(con, "biz_key_id"):
        con.execute(NOMINEE_SQL)
    if _has(con, "bankruptcy_flags"):
        lookback = petition_lookback_days()
        badge = ("NULL::BOOLEAN" if lookback is None
                 else f"coalesce(days_before_petition <= {lookback:d}, false)")  # fmt: skip
        con.execute(PETITION_SQL.format(before_petition=badge))
    con.execute(SOLD_BEFORE_SQL)


TABLES = ("transfer_flags", "sold_before_debt")


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    def one(sql: str) -> object:
        row = con.execute(sql).fetchone()
        return None if row is None else row[0]

    return {
        "deeds": one("SELECT count(*) FROM deed_inst"),
        "debtors_with_transfers_auto": one(
            "SELECT count(DISTINCT debtor_party_id) FROM transfer_flags WHERE decision = 'auto'"
        ),
        "debtors_with_transfers_review": one(
            "SELECT count(DISTINCT debtor_party_id) FROM transfer_flags WHERE decision = 'review'"
        ),
        "nominal_transfers": one("SELECT count(*) FROM transfer_flags WHERE nominal"),
        "nominal_threshold_set": nominal_max() is not None,
        "to_organizations": one("SELECT count(*) FROM transfer_flags WHERE grantee_org"),
        "nominee_llc": one("SELECT count(*) FROM transfer_flags WHERE nominee_llc"),
        "before_petition": one("SELECT count(*) FROM transfer_flags WHERE before_petition"),
        "petition_lookback_set": petition_lookback_days() is not None,
        "debtors_sold_before_debt_auto": one(
            "SELECT count(DISTINCT debtor_party_id) FROM sold_before_debt"
            " WHERE match_decision = 'auto'"
        ),
        "sold_before_debt": one("SELECT count(*) FROM sold_before_debt"),
    }
