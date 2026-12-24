"""Bankruptcy screen: debtors who appear as the debtor in a bankruptcy case in their state.

A debtor in bankruptcy is protected by the automatic stay (11 U.S.C. 362): collection on a
judgment stops, and a discharge can wipe it out. So a match here is a "do not act before
checking" flag, not a hard exclusion. Runs after equity.matching.resolve has built `debtors`,
`person_of` and `people` on the same connection.

Sources:
  RSS       the free CM/ECF RSS feeds of the state's bankruptcy courts (config/courts.yaml,
            ids ending in 'b'), polled every 2 hours (equity.refresh) since each feed holds
            about a day. Case number, chapter, caption and the docket entries seen so far.
  national  CourtListener's quarterly docket file (us.courtlistener.bankruptcy_dockets): the
            history of every bankruptcy court, filtered here to the state's bankruptcy courts
            (config/courts.yaml). Case number, caption, filed and terminated dates; no chapter
            and no docket text. It counts for every state with a bankruptcy court, so states
            whose feeds robots.txt closes (AR, MD, NM, UT) have a screen too.
Both give the debtor names (the caption), never an address, so matching is on the name alone,
within the state. A case in both has one case_uid (the national source uses the RSS form).

  person_name   person debtor, same name_key (two or more words) as a bankruptcy debtor
  org_name      organization debtor, same org_name_norm as a bankruptcy debtor
A caption that names several debtors or aliases ("JOHN DOE AND JANE DOE", "AKA") is split,
each name a debtor of the case.

Every flag is `review`: a common name in a large state is not proof. Status, first match wins:
'dismissed' (a docket entry: an order dismissing the case, not an adversary proceeding or an
appeal or one joint debtor; a motion, an objection or a denial is not enough; an entry the same
day or later that vacates the dismissal or reinstates or reopens the case undoes it, and a
certificate that the order was mailed does not bring it back),
'discharged' (a docket entry: an order of discharge of the debtor; discharging a trustee is not
one), 'closed' (the national docket has a termination date and no entry says why: the data
does not say discharged or dismissed, so neither is assumed), else 'open'. RSS entries start
when polling began, so a case first seen mid-way shows only the entries since.

Outputs (Parquet in the state's derived folder, git-ignored: they name people):
  bankruptcy_flags   person, debtor party, bankruptcy case, court, chapter, first/last entry
                     seen, filed/closed dates, status, match rule
  bankruptcy_affiliates  a person debtor's company (entities, auto rule) that is a bankruptcy
                     debtor under its registry name (org key = the case debtor's
                     org_name_norm): person, company, case, status, rule company_of_debtor.
                     Not a flag on the person: the action gate does not read it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.matching.resolve import _glob, name_variant_table

# Sources that cover every court: read only for the run state's bankruptcy courts.
NATIONAL = ("us.courtlistener.bankruptcy_dockets",)

SQL = """
CREATE TEMP TABLE bk_case AS
SELECT case_uid, any_value(court_id) AS court_id,
       any_value(nullif(regexp_extract(coalesce(nature_of_suit, ''), 'chapter (\\d+)', 1), ''))
           AS chapter,
       min(filed_on) AS filed_on, max(closed_on) AS closed_on
FROM bk_court_case WHERE case_type = 'bk' GROUP BY case_uid;
CREATE TEMP TABLE bk_status AS
WITH e AS (
    SELECT case_uid, entry_date, coalesce(text, '') AS text,
           -- a paper that asks, opposes or refuses, not an order that acts: the asking word
           -- comes before any "order" ("Motion for Order Dismissing Case")
           regexp_matches(text, '(?i)den(y|ied|ying)\\b')
             OR (regexp_matches(regexp_replace(text, '(?i)\\border\\b.*$', ''),
                   __ASKS__)
                 AND NOT regexp_matches(text, '(?i)\\bgrant(ed|ing)\\b')) AS no_act,
           -- a certificate that an order was mailed is dated after the order
           regexp_matches(text, '(?i)\\b(certificate|cert)\\b') AS mailed,
           regexp_matches(text, __VOIDS__)
             AS voids
    FROM bk_docket
), k AS (
    SELECT *,
           (voids AND (regexp_matches(text, '(?i)dismiss')
                       OR NOT regexp_matches(text, __OTHER__)))
             OR (regexp_matches(text, '(?i)\\breinstat\\w*')
                 AND NOT regexp_matches(text, '(?i)\\bstay\\b'))
             OR regexp_matches(text, '(?i)\\breopen\\w*\\b.*\\bcase\\b|\\bcase\\b.*\\breopened\\b')
             AS undone,
           regexp_matches(text, __DISMISSES__)
             AND NOT regexp_matches(text, '(?i)joint debtor') AS dismisses,
           regexp_matches(text, '(?i)order of discharge|discharging debtor|discharge of debtor')
             AND NOT regexp_matches(text, __NO_DISCHARGE__)
             AS discharges
    FROM e
), d AS (
    SELECT case_uid,
           max(entry_date) FILTER (WHERE dismisses AND NOT undone AND NOT mailed) AS dismissal,
           max(entry_date) FILTER (WHERE dismisses AND NOT undone) AS dismissal_seen,
           max(entry_date) FILTER (WHERE undone) AS reinstated_on,
           max(entry_date) FILTER (WHERE discharges AND NOT voids AND NOT mailed) AS discharge,
           max(entry_date) FILTER (WHERE discharges AND NOT voids) AS discharge_seen,
           max(entry_date) FILTER (WHERE voids AND regexp_matches(text, '(?i)discharg'))
             AS revoked_on
    FROM (SELECT case_uid, entry_date, text, mailed, voids,
                 undone AND NOT no_act AS undone, dismisses AND NOT no_act AS dismisses,
                 discharges AND NOT no_act AS discharges
          FROM k WHERE NOT (no_act AND voids))
    GROUP BY case_uid
), every AS (SELECT case_uid, min(entry_date) AS first_entry, max(entry_date) AS last_entry
             FROM bk_docket GROUP BY case_uid)
SELECT v.case_uid, v.first_entry, v.last_entry, d.reinstated_on,
       -- a mailing certificate alone proves the order only when nothing undid it
       CASE WHEN d.reinstated_on IS NULL THEN d.dismissal_seen
            WHEN d.dismissal > d.reinstated_on THEN d.dismissal END AS dismissed_on,
       CASE WHEN d.revoked_on IS NULL THEN d.discharge_seen
            WHEN d.discharge > d.revoked_on THEN d.discharge END AS discharged_on
FROM every v LEFT JOIN d USING (case_uid);
CREATE TEMP TABLE bk_debtor AS
SELECT DISTINCT cp.case_uid, p.party_id AS bk_party_id, p.raw_name, p.party_kind,
       p.org_name_norm, name_key(p.raw_name) AS name_key
FROM bk_case_party cp JOIN bk_party p USING (party_id)
WHERE cp.role = 'debtor' AND cp.case_uid IN (SELECT case_uid FROM bk_case);
CREATE TEMP TABLE bankruptcy_flags AS
WITH hits AS (
    SELECT DISTINCT d.party_id, b.case_uid, 'person_name' AS rule_id
    FROM debtors d JOIN bk_debtor b ON b.name_key = d.name_key
    WHERE d.party_kind <> 'org' AND coalesce(b.party_kind, '') <> 'org'
      AND name_words(d.name_key) >= 2
    UNION
    SELECT DISTINCT d.party_id, b.case_uid, 'org_name'
    FROM debtors d JOIN bk_debtor b ON b.org_name_norm = d.org_name_norm
    WHERE d.party_kind = 'org' AND b.party_kind = 'org' AND coalesce(d.org_name_norm, '') <> ''
)
SELECT po.person_id, pe.name AS person_name, h.party_id AS debtor_party_id, h.case_uid,
       c.court_id, c.chapter, s.first_entry, s.last_entry, c.filed_on, c.closed_on,
       __STATUS__ AS status,
       h.rule_id, 'review' AS decision
FROM hits h JOIN bk_case c USING (case_uid)
LEFT JOIN bk_status s USING (case_uid)
JOIN person_of po ON po.party_id = h.party_id
JOIN people pe ON pe.person_id = po.person_id;
"""

# The last docket event wins; one that was undone the same day or later does not count.
STATUS = """CASE WHEN s.dismissed_on > coalesce(s.discharged_on, DATE '0001-01-01')
                 THEN 'dismissed'
            WHEN s.discharged_on IS NOT NULL THEN 'discharged'
            WHEN c.closed_on > coalesce(s.reinstated_on, DATE '0001-01-01') THEN 'closed'
            ELSE 'open' END"""
SQL = SQL.replace("__STATUS__", STATUS)
# What a docket entry's own words say (SQL above).
_WORDS = {
    "ASKS": r"\b(motion|application|request|objection|opposition|response|hearing|memo)\b",
    "VOIDS": r"\b(vacat\w*|set(ting)? aside|rescind\w*|revok\w*|revocation)\b",
    "OTHER": r"\b(stay|hearing|lien|sale|discharg\w*|judgment|default)\b",
    "DISMISSES": r"order(/notice)? dismissing (the |this |chapter \d+ |bankruptcy )*"
                 r"(case|petition|chapter)|dismissing case|order to dismiss case",
    "NO_DISCHARGE": r"(without|w/ ?o)\b.*discharge|\b(delay\w*|waive\w*|complaint)\b",
}  # fmt: skip
for _name, _words in _WORDS.items():
    SQL = SQL.replace(f"__{_name}__", f"'(?i){_words}'")

V = "VARCHAR"
# Columns read per table; one a source's Parquet lacks reads as NULL of this type.
COLS: dict[str, dict[str, str]] = {
    "court_case": {"case_uid": V, "court_id": V, "case_type": V, "nature_of_suit": V,
                   "filed_on": "DATE", "closed_on": "DATE"},
    "case_party": {"case_uid": V, "party_id": V, "role": V},
    "party": {"party_id": V, "raw_name": V, "party_kind": V, "org_name_norm": V},
    "docket_entry": {"case_uid": V, "entry_date": "DATE", "text": V},
}  # fmt: skip
VIEWS = {"court_case": "bk_court_case", "case_party": "bk_case_party", "party": "bk_party",
         "docket_entry": "bk_docket"}  # fmt: skip


def _courts_yaml(config_dir: Path | None) -> dict[str, Any]:
    data = yaml.safe_load(((config_dir or CONFIG_DIR) / "courts.yaml").read_text())
    return data if isinstance(data, dict) else {}


def state_courts(state: str, config_dir: Path | None = None) -> list[str]:
    """The state's bankruptcy courts in config/courts.yaml, enabled feed or not."""
    courts = (_courts_yaml(config_dir).get("courts") or {}).get(state.upper()) or []
    return [str(c) for c in courts if str(c).endswith("b")]


def sources_for(state: str, config_dir: Path | None = None) -> list[str]:
    """The RSS sources of the state's enabled bankruptcy courts (config/courts.yaml), then the
    national sources when the state has a bankruptcy court at all."""
    enabled = set(_courts_yaml(config_dir).get("enabled") or [])
    courts = state_courts(state, config_dir)
    rss = [f"us.{c}.rss" for c in courts if c in enabled]
    return [*rss, *NATIONAL] if courts else rss


def state_of_fips(fips: str) -> str:
    """'24' -> 'MD'."""
    from equity.geo import counties

    for c in counties():
        if c.state_fips == fips:
            return c.state
    raise KeyError(f"unknown state FIPS {fips!r}")


def _select(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str],
            table: str) -> str | None:  # fmt: skip
    files = _glob(lake, sources, table)
    if files is None:
        return None
    src = f"read_parquet({files}, union_by_name=true)"
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
    cols = ", ".join(c if c in have else f"NULL::{t} AS {c}" for c, t in COLS[table].items())
    return f"SELECT {cols} FROM {src}"  # noqa: S608


def compute_views(
    con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], courts: list[str] | None
) -> None:
    """The bk_* views over the sources; a national source's cases only in `courts` (all of
    them when None)."""
    local = [s for s in sources if s not in NATIONAL]
    national = [s for s in sources if s in NATIONAL]
    for table, view in VIEWS.items():
        parts = []
        for group in (local, national):
            sel = _select(con, lake, group, table) if group else None
            if sel is None:
                continue
            if group is national and table == "court_case" and courts is not None:
                listed = ", ".join("'" + c.replace("'", "''") + "'" for c in courts)
                sel += f" WHERE court_id IN ({listed})" if courts else " WHERE false"
            parts.append(sel)
        if not parts:
            empty = ", ".join(f"NULL::{t} AS {c}" for c, t in COLS[table].items())
            parts.append(f"SELECT {empty} WHERE false")
        con.execute(f"CREATE TEMP VIEW {view} AS " + " UNION ALL BY NAME ".join(parts))


def compute(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    sources: list[str],
    state_fips: str | None = None,
) -> None:
    """state_fips: the run's state; a national source then counts only for that state's
    bankruptcy courts (config/courts.yaml). Without it a national source is read whole."""
    courts = None if state_fips is None else state_courts(state_of_fips(state_fips))
    compute_views(con, lake, sources, courts)
    first, flags = SQL.split("CREATE TEMP TABLE bankruptcy_flags", 1)
    con.execute(first)
    # Joint petitions and aliases in a caption ("JOHN DOE AND JANE DOE", "JOHN DOE AKA
    # JACK DOE"): each name is a debtor of the case.
    name_variant_table(con, "bk_name_variant", "SELECT raw_name FROM bk_debtor")
    con.execute(BK_VARIANT_SQL)
    con.execute("CREATE TEMP TABLE bankruptcy_flags" + flags)
    if _has(con, "debtor_companies") and _has(con, "biz"):
        con.execute(AFFILIATE_SQL)
    else:
        con.execute(AFFILIATE_EMPTY_SQL)


def _has(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]
    ).fetchone()
    return bool(row and row[0])


# A person debtor's company (entities.debtor_companies, auto rule) that is the debtor of a
# bankruptcy case under the company's registry name. Kept apart from bankruptcy_flags: the
# company's case does not stay collection from the person, so the action gate does not read
# it. Every row is `review`, as the name rules above.
AFFILIATE_SQL = """
CREATE TEMP TABLE bankruptcy_affiliates AS
SELECT DISTINCT po.person_id, pe.name AS person_name, dc.debtor_party_id, dc.sos_id,
       dc.business_name, b.case_uid, c.court_id, c.chapter, c.filed_on, c.closed_on,
       __STATUS__ AS status,
       'company_of_debtor' AS rule_id, 'review' AS decision
FROM debtor_companies dc JOIN biz z ON z.sos_id = dc.sos_id
JOIN bk_debtor b ON b.party_kind = 'org' AND b.org_name_norm = z.org_key
JOIN bk_case c ON c.case_uid = b.case_uid
LEFT JOIN bk_status s ON s.case_uid = b.case_uid
JOIN person_of po ON po.party_id = dc.debtor_party_id
JOIN people pe ON pe.person_id = po.person_id
WHERE dc.decision = 'auto' AND dc.rule_id = 'person_officer_address'
  AND coalesce(z.org_key, '') <> '';
"""
AFFILIATE_SQL = AFFILIATE_SQL.replace("__STATUS__", STATUS)
AFFILIATE_EMPTY_SQL = """
CREATE TEMP TABLE bankruptcy_affiliates (person_id VARCHAR, person_name VARCHAR,
    debtor_party_id VARCHAR, sos_id VARCHAR, business_name VARCHAR, case_uid VARCHAR,
    court_id VARCHAR, chapter VARCHAR, filed_on DATE, closed_on DATE, status VARCHAR,
    rule_id VARCHAR, decision VARCHAR);
"""


BK_VARIANT_SQL = """
INSERT INTO bk_debtor
SELECT DISTINCT b.case_uid, b.bk_party_id, b.raw_name, v.party_kind, v.org_name_norm,
       name_key(v.variant)
FROM bk_debtor b JOIN bk_name_variant v ON v.raw_name = b.raw_name
WHERE v.kind NOT IN ('trust', 'estate')
  AND (v.party_kind = 'org' OR name_words(name_key(v.variant)) >= 2);
"""
TABLES = ("bankruptcy_flags", "bankruptcy_affiliates")


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    def one(sql: str) -> object:
        row = con.execute(sql).fetchone()
        return None if row is None else row[0]

    return {
        "bankruptcy_cases_seen": one("SELECT count(*) FROM bk_case"),
        "people_flagged": one("SELECT count(DISTINCT person_id) FROM bankruptcy_flags"),
        "people_flagged_by_status": dict(con.execute(
            "SELECT status, count(DISTINCT person_id) FROM bankruptcy_flags GROUP BY 1 ORDER BY 1"
        ).fetchall()),
        "people_with_parcels_flagged": one(
            "SELECT count(DISTINCT f.person_id) FROM bankruptcy_flags f "
            "JOIN people p USING (person_id) WHERE p.parcels > 0"
        ),
    }  # fmt: skip
