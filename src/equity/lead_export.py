"""Lead export and contact log for a match run. Exact rules, no AI.

    uv run python -m equity.lead_export export --run NY [--min-amount 30000] [--county 36061]
        [--search commercial_judgments] [--registry ny.dos.corporations] [--out leads.csv]
        [--index data/search_index.duckdb]
    uv run python -m equity.lead_export log add --claim <claim_uid> --channel phone \
        --note "left a message with the holder's counsel"
    uv run python -m equity.lead_export log list [--claim <claim_uid>]

`export` writes one CSV row per unpaid claim of record in the run (claims.parquet: is_claim
and not released), largest first, with every column the run holds about it:

  claim          claim_uid, kind, source, debt kind, legal form, amount, date, and payoffs:
                 'payoffs not checked' where no one can say it is unpaid (equity.matching.payoffs)
  holder         the creditor of record as written, the registry entities it names and their
                 status as printed (fact holder_registry_status), and with --registry the
                 entities' principal address from those registry sources
  attorney       the attorney of record where the court source names one
  debtors        the people the claim names (people.parquet), their ids and debtor parties
  reasons        every derived fact (docs/definitions.md) on the claim, its debtor parties or
                 people, by name; yes/no facts only when yes
  assets         auto-matched parcels, their counties, and from debtor_summary the parcel
                 value and, where the run reads recorder sources, the gross equity estimate
  contacts       entries in the contact log for the claim, and the last one's date
  context        only with --index <search index>: per matched parcel, its listings by kind,
                 the deed chain's open holders with their tenancy, and the debtor's name in
                 the state's rental registration name lists (CONTEXT_COLUMNS; a same-name
                 match is a lead, never identity). Without --index the CSV is unchanged

Filters: --min-amount, --county (a matched parcel in that county FIPS), --search (only
claims a saved search's output lists, by claim_uid or judgment_uid; run equity.rules.searches
first). No rank: ordering by flag count waits on the owner's list of which flags count.

`log` keeps a private, append-only contact log (data/derived/contact_log.jsonl, git-ignored:
it names people): one JSON line per contact with the UTC time, claim, channel and note.
Lines are never edited or removed by this tool.

`intake` writes the same run's claims in the buyer's judgment intake template
(config/intake_template.yaml: the template's 119 columns in its order, its dropdown values),
one row per claim, released ones included and shown as such (the template keeps every
judgment and flags it). A column is filled only from a run table; every other column is left
blank, never guessed (INTAKE_FIELDS says how each filled column is read). Liens ahead of each
claim and the equity behind it are worked out per claim (equity.matching.liens_ahead), beside
the debtor-wide equity_est that `export` keeps.
    uv run python -m equity.lead_export intake --run NY [--min-amount 30000] [--no-header]
                                               [--keep statistics_only ...]

Before writing, the intake screens (config/intake_screens.yaml, equity.intake_screen) take
out rows the buyer cannot use, into intake_<date>_excluded.csv with the reason first:
placeholder debtors (Schedule A sellers, Does), intellectual-property cases, debtors that
are active FDIC-insured banks or SEC reporting companies (exact name match), consumer claims
below the configured minimum, and rows only the FJC statistics file states (no docket: no
award, no satisfaction; their amount moves to Amount source and they are flagged
needs_docket). `--keep <reason>` keeps a reason's rows in the main sheet, flagged. A
bankruptcy whose debtor has the debtor's name (the run's bankruptcy_flags) fills the
bankruptcy columns as a name match to review.

Output names people: it goes under data/derived/ (git-ignored) and nowhere else.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import (
    big_creditors,
    buy_box,
    facts,
    forensic,
    freshness,
    intake_court,
    intake_docket,
    intake_liens,
    intake_screen,
    search_index,
)
from equity.matching import holders, liens_ahead
from equity.matching.derived_facts import obligor_classes
from equity.matching.resolve import DERIVED, LAKE, STATES, _view, kind_attributes
from equity.search import show_parcel

CONTACT_LOG = DERIVED / "contact_log.jsonl"
TEMPLATE = Path(__file__).resolve().parents[2] / "config" / "intake_template.yaml"
BIZ_COLS = {"sos_id": "VARCHAR", "principal_address_id": "VARCHAR"}
ADDR_COLS = {"address_id": "VARCHAR", "line1": "VARCHAR", "city": "VARCHAR",
             "state": "VARCHAR", "zip5": "VARCHAR"}  # fmt: skip
# Optional run tables and the empty shape each takes when a run lacks it.
OPTIONAL = {
    "matches": "SELECT NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS parcel_uid, "
               "NULL::VARCHAR AS decision, NULL::VARCHAR AS debtor_party_id WHERE false",
    "derived_fact": "SELECT NULL::VARCHAR AS subject_id, NULL::VARCHAR AS fact, "
                    "NULL::BOOLEAN AS value_bool, NULL::VARCHAR AS related_id, "
                    "NULL::VARCHAR AS value_text, NULL::DOUBLE AS value_num WHERE false",
    "people": "SELECT NULL::VARCHAR AS person_id, NULL::VARCHAR AS name WHERE false",
    "debtor_summary": "SELECT NULL::VARCHAR AS debtor_party_id, NULL::DOUBLE AS parcel_value, "
                      "NULL::DOUBLE AS equity_est WHERE false",
    "debtor_companies": "SELECT NULL::VARCHAR AS debtor_party_id, NULL::VARCHAR AS sos_id, "
                        "NULL::VARCHAR AS business_name, NULL::VARCHAR AS rule_id, "
                        "NULL::VARCHAR AS decision, NULL::BOOLEAN AS ambiguous WHERE false",
    "debtor_company_parcels": "SELECT NULL::VARCHAR AS debtor_party_id, NULL::VARCHAR AS sos_id, "
                              "NULL::VARCHAR AS business_name, NULL::VARCHAR AS decision, "
                              "NULL::VARCHAR AS parcel_uid, NULL::VARCHAR AS owner_name, "
                              "NULL::DOUBLE AS parcel_value WHERE false",
    **liens_ahead.EMPTY,
}  # fmt: skip
# Registry entities that are assets in themselves, by the id prefix their source gives them:
# a motor carrier registration (FMCSA census) and USPTO marks and patents. Every other linked
# registry entity is listed under entities.
ASSET_IDS = {
    "USDOT:": "motor carrier (FMCSA)",
    "USPTO-TM:": "trademark owner (USPTO)",
    "USPTO-TA:": "trademark assignee (USPTO)",
    "USPTO-PA:": "patent assignee (USPTO)",
}

EXPORT_SQL = """
WITH c AS (
    SELECT * FROM claims
    WHERE is_claim {unpaid} AND coalesce(amount, 0) >= $min_amount {only}
), lots AS (
    SELECT instrument_uid AS claim_uid, list(DISTINCT parcel_uid ORDER BY parcel_uid) AS parcels,
           list(DISTINCT left(parcel_uid, 5) ORDER BY left(parcel_uid, 5)) AS counties
    FROM matches WHERE decision = 'auto' AND parcel_uid IS NOT NULL
    GROUP BY instrument_uid
), holder AS (
    SELECT subject_id AS claim_uid,
           string_agg(DISTINCT related_id, '; ' ORDER BY related_id) AS holder_sos_ids,
           string_agg(DISTINCT related_id || ' ' || value_text, '; ') AS holder_registry_status
    FROM derived_fact WHERE fact = 'holder_registry_status' GROUP BY subject_id
), haddr AS (
    SELECT f.subject_id AS claim_uid,
           string_agg(DISTINCT concat_ws(', ', a.line1, a.city, a.state, a.zip5), '; ')
               AS holder_registry_address
    FROM derived_fact f JOIN h_biz b ON b.sos_id = f.related_id
    JOIN h_addr a ON a.address_id = b.principal_address_id
    WHERE f.fact = 'holder_registry_status' GROUP BY f.subject_id
), who AS (
    SELECT x.claim_uid, string_agg(DISTINCT p.name, '; ' ORDER BY p.name) AS debtor_names
    FROM (SELECT claim_uid, unnest(person_ids) AS person_id FROM c) x
    JOIN people p ON p.person_id = x.person_id GROUP BY x.claim_uid
), subj AS (
    SELECT claim_uid, claim_uid AS sid FROM c
    UNION SELECT claim_uid, unnest(debtor_party_ids) FROM c
    UNION SELECT claim_uid, unnest(person_ids) FROM c
), reasons AS (
    SELECT s.claim_uid, string_agg(DISTINCT f.fact, '; ' ORDER BY f.fact) AS reasons
    FROM subj s JOIN derived_fact f ON f.subject_id = s.sid
    WHERE coalesce(f.value_bool, true) GROUP BY s.claim_uid
), val AS (
    SELECT x.claim_uid, max(d.parcel_value) AS parcel_value, max(d.equity_est) AS equity_est
    FROM (SELECT claim_uid, unnest(debtor_party_ids) AS party_id FROM c) x
    JOIN debtor_summary d ON d.debtor_party_id = x.party_id GROUP BY x.claim_uid
), log AS (
    SELECT claim_uid, count(*) AS contacts, max(contacted_at)::DATE AS last_contact_on
    FROM contact_log GROUP BY claim_uid
)
SELECT c.claim_uid, c.claim_kind, c.source_id, c.debt_kind, c.legal_form,
       CAST(c.amount AS DOUBLE) AS amount, c.claim_on, c.payoffs,
       array_to_string(c.creditor_names, '; ') AS holder_names, h.holder_sos_ids,
       h.holder_registry_status, ha.holder_registry_address,
       array_to_string(c.attorney_names, '; ') AS attorney_names,
       w.debtor_names, array_to_string(c.person_ids, '; ') AS person_ids,
       array_to_string(c.debtor_party_ids, '; ') AS debtor_party_ids, r.reasons,
       len(coalesce(l.parcels, [])) AS parcels_matched,
       array_to_string(l.parcels, '; ') AS parcels, array_to_string(l.counties, '; ') AS counties,
       v.parcel_value, v.equity_est, coalesce(g.contacts, 0) AS contacts, g.last_contact_on
FROM c LEFT JOIN lots l USING (claim_uid) LEFT JOIN holder h USING (claim_uid)
LEFT JOIN haddr ha USING (claim_uid) LEFT JOIN who w USING (claim_uid)
LEFT JOIN reasons r USING (claim_uid) LEFT JOIN val v USING (claim_uid)
LEFT JOIN log g USING (claim_uid)
WHERE $county IS NULL OR list_contains(coalesce(l.counties, []), $county)
ORDER BY c.amount DESC NULLS LAST, c.claim_on NULLS LAST, c.claim_uid
"""


def _table(con: duckdb.DuckDBPyConnection, name: str, path: Path) -> None:
    src = path.as_posix().replace("'", "''")
    con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{src}')")  # noqa: S608


def read_log(path: Path = CONTACT_LOG) -> list[dict[str, Any]]:
    """Every contact log line, oldest first."""
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def add_contact(claim_uid: str, channel: str, note: str, path: Path = CONTACT_LOG,
                now: dt.datetime | None = None) -> dict[str, Any]:  # fmt: skip
    """Append one contact to the log (never rewrites earlier lines)."""
    if not claim_uid or not channel:
        raise ValueError("a contact needs a claim and a channel")
    row = {"at": (now or dt.datetime.now(dt.UTC)).isoformat(timespec="seconds"),
           "claim_uid": claim_uid, "channel": channel, "note": note}  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row


OBLIGOR_COLS = {"judgment_uid": "VARCHAR", "party_id": "VARCHAR", "source_id": "VARCHAR",
                "superseded_at": "VARCHAR"}  # fmt: skip


def _own_debtors(con: duckdb.DuckDBPyConnection, folder: Path, lake: Path) -> int:
    """Keep on each court judgment only the debtors the court prints on it. The match run gives a
    judgment every debtor of its court file, and one file can hold dozens of judgments against
    different people: each would read as owed by all of them, on all their parcels. Replaces the
    views `claims` and `matches` where the court prints fewer names (judgment_obligor); a source
    that prints none is left as it is. The claims changed are in own_debtors; returns how many."""
    con.execute("CREATE TEMP TABLE own_debtors (claim_uid VARCHAR, who VARCHAR[], "
                "person_ids VARCHAR[], in_file BIGINT)")  # fmt: skip
    found = con.execute("SELECT DISTINCT source_id FROM claims WHERE claim_kind = 'judgment' "
                        "AND len(debtor_party_ids) > 1 AND source_id IS NOT NULL")  # fmt: skip
    sources = sorted(r[0] for r in found.fetchall())
    if not sources:
        return 0
    _view(con, "own_obligor", lake, sources, "judgment_obligor", OBLIGOR_COLS)
    people = folder / "person_of.parquet"
    if people.exists():
        _table(con, "own_person_of", people)
    else:
        con.execute("CREATE VIEW own_person_of AS SELECT NULL::VARCHAR AS party_id, "
                    "NULL::VARCHAR AS person_id WHERE false")  # fmt: skip
    con.execute("""
        INSERT INTO own_debtors
        WITH ob AS (
            SELECT source_id, judgment_uid, list(DISTINCT party_id ORDER BY party_id) AS who
            FROM own_obligor WHERE party_id IS NOT NULL AND superseded_at IS NULL GROUP BY ALL
        ), cut AS (
            SELECT c.claim_uid, list_sort(list_intersect(c.debtor_party_ids, ob.who)) AS who,
                   c.person_ids, len(c.debtor_party_ids) AS in_file
            FROM claims c JOIN ob ON ob.source_id = c.source_id AND ob.judgment_uid = c.claim_uid
            WHERE c.claim_kind = 'judgment'
              AND len(list_intersect(c.debtor_party_ids, ob.who))
                  BETWEEN 1 AND len(list_distinct(c.debtor_party_ids)) - 1
        ), per AS (
            SELECT x.claim_uid, list(DISTINCT p.person_id ORDER BY p.person_id) AS ids
            FROM (SELECT claim_uid, unnest(who) AS party_id FROM cut) x
            JOIN own_person_of p USING (party_id) GROUP BY ALL
        )
        SELECT cut.claim_uid, cut.who, coalesce(per.ids, []), cut.in_file
        FROM cut LEFT JOIN per USING (claim_uid)""")
    n = con.execute("SELECT count(*) FROM own_debtors").fetchone()
    if not n or not n[0]:
        return 0
    con.execute("ALTER VIEW claims RENAME TO claims_file")
    con.execute("ALTER VIEW matches RENAME TO matches_file")
    con.execute("""
        CREATE TEMP VIEW claims AS
        SELECT c.* REPLACE (coalesce(o.who, c.debtor_party_ids) AS debtor_party_ids,
                            coalesce(o.person_ids, c.person_ids) AS person_ids)
        FROM claims_file c LEFT JOIN own_debtors o USING (claim_uid)""")
    con.execute("""
        CREATE TEMP VIEW matches AS
        SELECT m.* FROM matches_file m LEFT JOIN own_debtors o ON o.claim_uid = m.instrument_uid
        WHERE o.claim_uid IS NULL OR list_contains(o.who, m.debtor_party_id)""")
    return int(n[0])


# A cell lists at most this many items: a spreadsheet refuses a cell over 32,767 characters.
CELL_ITEMS = 25


def _listed(items: list[str]) -> str:
    more = len(items) - CELL_ITEMS
    return "; ".join(items[:CELL_ITEMS] + ([f"and {more} more not listed"] if more > 0 else []))


def _open(folder: Path, lake: Path, registry: list[str], log: Path
          ) -> tuple[duckdb.DuckDBPyConnection, str]:  # fmt: skip
    """A connection with the run's tables as views (an absent optional table is empty) and the
    contact log; returns it with the name of the debtor summary to read equity from."""
    if not (folder / "claims.parquet").exists():
        raise FileNotFoundError(f"no claims.parquet in {folder} (run the match first)")
    con = duckdb.connect()
    _table(con, "claims", folder / "claims.parquet")
    if "payoffs" not in {r[0] for r in con.execute("DESCRIBE claims").fetchall()}:
        # a run from before the label: nothing is said
        con.execute("ALTER VIEW claims RENAME TO claims_v")
        con.execute("CREATE VIEW claims AS SELECT *, NULL::VARCHAR AS payoffs FROM claims_v")
    for name, empty in OPTIONAL.items():
        path = folder / f"{name}.parquet"
        if path.exists():
            _table(con, name, path)
        else:
            con.execute(f"CREATE VIEW {name} AS {empty}")
    if "equity_est" not in {r[0] for r in con.execute("DESCRIBE debtor_summary").fetchall()}:
        con.execute("CREATE OR REPLACE VIEW debtor_summary_v AS "
                    "SELECT *, NULL::DOUBLE AS equity_est FROM debtor_summary")  # fmt: skip
        sql_summary = "debtor_summary_v"
    else:
        sql_summary = "debtor_summary"
    _own_debtors(con, folder, lake)
    _view(con, "h_biz", lake, registry, "business", BIZ_COLS)
    _view(con, "h_addr", lake, registry, "address", ADDR_COLS)
    con.execute("CREATE TEMP TABLE contact_log (contacted_at TIMESTAMP, claim_uid VARCHAR)")
    rows = [(r["at"], r["claim_uid"]) for r in read_log(log)]
    if rows:
        con.executemany("INSERT INTO contact_log VALUES (?, ?)", rows)
    return con, sql_summary


def _query(
    con: duckdb.DuckDBPyConnection, sql_summary: str, only: str, unpaid: bool,
    min_amount: float, county: str | None,
) -> tuple[list[str], list[tuple[Any, ...]]]:  # fmt: skip
    # Every piece is this module's own text or a column name checked by the caller.
    sql = EXPORT_SQL.format(only=only, unpaid="AND NOT released" if unpaid else "")
    sql = sql.replace("JOIN debtor_summary d", f"JOIN {sql_summary} d")
    cur = con.execute(sql, {"min_amount": min_amount, "county": county})
    return [d[0] for d in cur.description], cur.fetchall()


# The columns `export --index` adds, after the run's own, and how each is read from the
# search index (equity.facts.parcel_context_facts, as the fact sheet gives them per parcel).
# Facts only: no label, no score. Each list cell is "; "-separated, every item led by its
# parcel_uid; a parcel the index does not hold adds nothing.
CONTEXT_COLUMNS: dict[str, str] = {
    "parcel_listings": "per matched parcel and listing kind (rental registration, short-term "
    "rental, building permit: equity.parcel_context), the listings on the parcel, how many name "
    "a party with an owner of record's name key (a same-name lead, never identity), and the "
    "first and last date as printed; a kind with 0 listings was searched (a source of it covers "
    "the county) and none found; a kind absent was not searched",
    "parcel_chain_open_holders": "per matched parcel, the holders the deed chain leaves open "
    "(no later deed loaded: equity.chain_of_title), each as printed with its ref, the date its "
    "deed opened it and the tenancy the grantee string prints, where it prints one",
    "rental_name_list_matches": "how many names in the rental registration name lists "
    "(config/parcel_context.yaml rental_name_lists) of the parcel's state carry a debtor's name "
    "key (two or more words; from the claim's debtor parties in the index and its people's "
    "names): a same-name lead, never identity, and never a parcel (the lists name owners, not "
    "which parcel is let)",
    "rental_name_list_same_address": "how many of those names have an address that is the "
    "parcel's situs or an owner's mailing address (match same_name_key_and_address)",
    "rental_name_list_refs": "each such name's ref and its basis: same_name_key_and_address or "
    "same_name_key (name only)",
}


def _name_keys(con: duckdb.DuckDBPyConnection, source_id: str | None, party_ids: str | None,
               names: str | None) -> list[str]:  # fmt: skip
    """The debtor's name keys: of the claim's debtor parties as the index holds them (no name
    flag), then of its people's names (the index's name_key macro); two or more words only."""
    keys: list[str] = []
    ids = [x for x in (party_ids or "").split("; ") if x]
    if source_id and ids:
        keys += [str(r[0]) for r in con.execute(
            "SELECT DISTINCT name_key FROM names WHERE source_id = ? AND name_flag IS NULL "
            "AND list_contains(?, party_id) ORDER BY 1", [source_id, ids]).fetchall()
            if r[0]]  # fmt: skip
    for n in [x for x in (names or "").split("; ") if x]:
        row = con.execute("SELECT name_key(?)", [n]).fetchone()
        if row and row[0]:
            keys.append(str(row[0]))
    return list(dict.fromkeys(k for k in keys if len(k.split()) >= 2))


def context_cells(con: duckdb.DuckDBPyConnection, source_id: str | None,
                  party_ids: str | None, names: str | None, parcels: str | None
                  ) -> list[Any]:  # fmt: skip
    """CONTEXT_COLUMNS for one export row, from a search index connection (search_index
    .connect, read-only) and the row's source, debtor party ids, debtor names and parcels."""
    keys = _name_keys(con, source_id, party_ids, names)
    listings: list[str] = []
    holders: list[str] = []
    rentals: dict[str, dict[str, Any]] = {}
    for uid in [x for x in (parcels or "").split("; ") if x]:
        for i, rec in enumerate(show_parcel(con, uid)):
            row = con.execute("SELECT state FROM sources WHERE source_id = ?",
                              [rec["source_id"]]).fetchone()  # fmt: skip
            ctx = facts.parcel_context_facts(con, uid, rec, keys, str(row[0]) if row else "")
            # the listings are the parcel's: the same on each source's record
            for kind, v in ctx["listings"].items() if i == 0 else ():
                span = " to ".join(str(d) for d in dict.fromkeys(
                    (v["first_dated_on"], v["last_dated_on"])) if d)  # fmt: skip
                note = f"owner name key {v['owner_name_key_listings']}"
                note += f", {span}" if span else ""
                listings.append(f"{uid} {kind} {v['listings']} ({note})")
            for h in ctx["chain_open_holders"]:
                tenancy = f", tenancy {h['tenancy']}" if h["tenancy"] else ""
                text = f"{uid} {h['raw_name']} ({h['ref']}, from {h['valid_from']}{tenancy})"
                if text not in holders:
                    holders.append(text)
            for m in ctx["rental_name_list_matches"]:
                if m["same_address"] or m["ref"] not in rentals:
                    rentals[m["ref"]] = m
    refs = [f"{ref} {r['match']}" for ref, r in sorted(rentals.items())]
    same = sum(1 for r in rentals.values() if r["same_address"])
    return ["; ".join(listings), "; ".join(holders), len(rentals), same, "; ".join(refs)]


def _add_context(cols: list[str], data: list[tuple[Any, ...]], index: Path
                 ) -> tuple[list[str], list[tuple[Any, ...]]]:  # fmt: skip
    if not index.exists():
        raise FileNotFoundError(f"no search index at {index}")
    at = {c: cols.index(c) for c in ("source_id", "debtor_party_ids", "debtor_names", "parcels")}
    con = search_index.connect(index, read_only=True)
    try:
        data = [(*r, *context_cells(con, *(r[at[c]] for c in at))) for r in data]
    finally:
        con.close()
    return [*cols, *CONTEXT_COLUMNS], data


def export(run: str, out: Path, *, derived: Path = DERIVED, lake: Path = LAKE,
           min_amount: float = 0.0, county: str | None = None, search: str | None = None,
           registry: list[str] | None = None, log: Path = CONTACT_LOG,
           index: Path | None = None, as_of: dt.date | None = None,
           freshness_cache: Path = freshness.CACHE) -> int:  # fmt: skip
    """Write the run's unpaid claims to `out` as CSV; returns the row count. With `index` (a
    search index), CONTEXT_COLUMNS follow the run's columns; DATE_COLUMNS close every row."""
    folder = derived / run.lower()
    con, sql_summary = _open(folder, lake, registry or [], log)
    only = ""
    if search:
        path = folder / "searches" / f"{search}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"no output for search {search} in {folder / 'searches'}")
        _table(con, "only_rows", path)
        have = {r[0] for r in con.execute("DESCRIBE only_rows").fetchall()}
        key = next((k for k in ("claim_uid", "judgment_uid") if k in have), None)
        if key is None:
            raise ValueError(f"search {search} lists no claim_uid or judgment_uid")
        only = f"AND claim_uid IN (SELECT {key} FROM only_rows)"  # noqa: S608
    cols, data = _query(con, sql_summary, only, True, min_amount, county)
    if index is not None:
        cols, data = _add_context(cols, data, index)
    cols, data = add_dates(cols, data, as_of or dt.datetime.now(dt.UTC).date(), lake,
                           freshness_cache)  # fmt: skip
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(data)
    return len(data)


# The columns every export ends with: when the claim's source was last read
# (equity.freshness: the lake's fetch log, or the saved dates of `freshness refresh`), and a
# warning when that debt source is over STALE_DAYS old on the export's date.
DATE_COLUMNS: dict[str, str] = {
    "source_read_on": "the date the claim's source was last read; blank when not known",
    "source_read_basis": "how that date is known: fetched (the source's fetch log) or not known",
    "source_stale": "a warning when the source was read over 30 days before the export, or "
    "its read date is not known; blank otherwise",
}


def add_dates(cols: list[str], data: list[tuple[Any, ...]], on: dt.date, lake: Path,
              cache: Path) -> tuple[list[str], list[tuple[Any, ...]]]:  # fmt: skip
    """DATE_COLUMNS after the row's own, by its source_id."""
    at = cols.index("source_id")
    reads = freshness.last_read({r[at] for r in data if r[at]}, None, lake, cache)
    out = []
    for r in data:
        read = reads.get(r[at]) if r[at] else None
        if read is None:
            out.append((*r, None, "not known", "source not named"))
            continue
        out.append((*r, read.read_on, read.basis, freshness.stale(read, on) or None))
    return [*cols, *DATE_COLUMNS], out


# How each intake field is read from the run's tables (config/intake_template.yaml names
# them). Nothing here is an estimate of a fact a table does not hold.
INTAKE_FIELDS: dict[str, str] = {
    "claim_uid": "the claim's id in the run (claims.parquet)",
    "source_id": "the source the claim was loaded from",
    "state": "the source's state (the first part of its id); blank for national sources",
    "county": "the county whose court or clerk holds the judgment (equity.intake_court); blank "
    "for federal and statewide courts and for liens no loaded judgment names",
    "court_name": "the court's name; for a transcript, the issuing court as the clerk prints it",
    "case_number": "the case number as the court prints it",
    "court_level": "judgment_detail.court_level, where the court source gives it",
    "case_type": "case type and federal nature-of-suit code as the court source prints them",
    "entry_date": "a court judgment's entry date (claims.claim_on); blank for recorded "
    "instruments and writ rows",
    "entry_method": "judgment_detail.entry_method, where the court source gives it",
    "service_method": "judgment_detail.service_method, where the court source gives it",
    "served_on": "judgment_detail.served_on: the date the docket shows the defendant served",
    "defendant_appeared": "true where the court source names the defendant's lawyer or the "
    "docket shows the defendant's answer (judgment_detail.defendant_represented, "
    "defendant_appeared)",
    "creditor_names": "the creditor of record as written: the original creditor (a later "
    "holder is in holder_of_record)",
    "assignments": "each assignment of record, oldest first: date, assignor to assignee, and "
    "the document or record that says so (equity.matching.holders)",
    "assignment_count": "how many assignments of record (statements of one assignment merged)",
    "holder_of_record": "the assignees of the latest assignment of record, when it names them; "
    "for a statistics-file row with a pulled docket, the filer of the latest docket entry "
    "stating an assignment, when the docket types it as a holder (equity.intake_docket.holder); "
    "blank when no assignment is loaded (the creditor may have sold it in a record not loaded)",
    "creditor_class": "government: the source's creditors are all government "
    "(config/debt_kinds.yaml) or every creditor name matches the public "
    "class of config/derived_facts.yaml obligor_class",
    "attorney_names": "the attorney of record, where the court source names one",
    "debtor_names": "the people the claim names (people.parquet)",
    "debtor_address": "each debtor's address as the judgment record prints it",
    "other_debtors": "everyone else the record prints as owing the judgment",
    "guarantor": "true when the record prints a guarantor; never no",
    "joint_several": "true when the record prints joint and several liability; never no",
    "debtor_kind": "person or org when every debtor party of the claim is that kind",
    "amount": "the claim's amount as the source states it; blank for a statistics-file row "
    "(the FJC figure is in amount_source, not the award)",
    "principal": "the principal, where the court prints it beside interest or costs",
    "interest": "prejudgment interest, where the court prints it apart",
    "costs": "costs, where the court prints them apart",
    "rate_pct": "the post-judgment rate the court prints, in percent; a state's legal rate is "
    "never filled in",
    "rate_basis": "says the rate is the court's own, where one is printed",
    "payments": "partial satisfactions of record, date and amount",
    "amount_source": "where amount comes from; for an FJC statistics-file row, its figure and "
    "that it is not the award (equity.intake_screen)",
    "bankruptcy": "a bankruptcy case whose debtor has the claim debtor's name "
    "(bankruptcy_flags.parquet): a name match to review, never a confirmed filing",
    "bankruptcy_case": "court and case of each name-matched bankruptcy",
    "bankruptcy_chapter": "chapter of each name-matched bankruptcy, where the docket gives it",
    "bankruptcy_filed": "filing date of each name-matched bankruptcy",
    "bankruptcy_outcome": "dismissed, discharged, closed or open, from the bankruptcy docket",
    "satisfaction": "satisfied: a recorded release of the instrument was found (a court "
    "judgment's release may be a satisfaction or a vacatur: see lead_flags)",
    "lien_recorded": "true for a recorded lien (legal form recorded_lien)",
    "first_lien_date": "a recorded lien's recording date",
    "parcels": "auto-matched parcels only (parcel ids, county FIPS first): the debt names the "
    "parcel, or the debtor's name with the owner's address (or a business name with its ZIP); "
    "review-grade matches are a lead flag and a note, never a link, and a name alone is "
    "never either",
    "parcels_matched": "how many auto-matched parcels",
    "homestead": "true when derived fact homestead_exemption_parcels is above 0 for one of "
    "the claim's people",
    "liens_ahead": "each open lien dated on or before the claim on one of its auto-matched "
    "parcels, oldest first: date, type, holder, stated amount, parcels, the reasons it looks "
    "unperfected, ref (equity.matching.liens_ahead: the run's open claims and open mortgages); "
    "with --index, followed by each linked parcel's lien stack in the search index (open "
    "encumbrances and delinquent tax listings ahead of the claim's date: equity.intake_liens), "
    "and the parcel's value less them, when every amount is stated, in equity_basis",
    "equity_behind": "the claim's parcels' values less every lien ahead at its stated amount, "
    "in recorded order; blank with no value, or where mortgages were not checked "
    "(equity.matching.liens_ahead)",
    "equity_basis": "each parcel's value with its source, basis and tax year, the liens "
    "subtracted, and the second estimate with the liens that look unperfected removed",
    "entities": "registry entities an auto rule links to one of the claim's debtor parties "
    "(debtor_companies: the debtor's own organization, or a company the debtor is an officer "
    "of at the same address): name, id and rule; asset registries are under other_assets",
    "entity_property": "parcels those entities own (debtor_company_parcels): parcel, owner "
    "name, the entity, and the parcel's value where loaded",
    "other_assets": "linked entities from asset registries (ASSET_IDS: FMCSA motor carrier "
    "registrations, USPTO trademark owners and patent and trademark assignees): kind, name, "
    "id and rule. Aircraft and documented vessels are not loaded",
    "other_claims": "the run's other claims naming one of the same people: creditor, amount, "
    "date, whether a release was found, and the claim id",
    "paid_another": "true when another claim of the run naming one of the same people has a "
    "release found; a judgment the court vacated is not one",
    "claim_class": "commercial when the commercial_judgments search lists the claim; consumer "
    "when the debtor is a person and a creditor is a consumer lender or debt buyer "
    "(config/intake_screens.yaml)",
    "lead_flags": "every saved search whose output lists the claim, one of its people, one "
    "of its debtor parties or one of its matched parcels; release_found; assignment_found; "
    "the intake screens' flags (needs_docket, name_cut, consumer_creditor) and, on a kept "
    "row, the screen reasons it was kept despite",
    "notes": "the buy-box flags the row meets, then refs to re-derive the row: source and "
    "claim id, people, debtor parties, the creditor's registry status, contacts logged, "
    "derived facts, and the docket read for a statistics-file row",
    "docket_url": "a statistics-file row's docket on CourtListener (equity.intake_docket)",
    "case_filed_on": "the docket's filing date, where its docket was pulled",
    "documents_pulled": "which docket entries CourtListener holds (it rarely holds all)",
    "satisfaction_date": "the date of a docket entry whose text says satisfaction",
    "execution_status": "docket entries whose text says writ, garnishment, registration in "
    "another court or post-judgment discovery",
    "last_enforcement_on": "the latest of those entries' dates",
    "last_docket_entry_on": "CourtListener's date of the docket's last filing",
    "priority": "1-based rank by the buy box (config/buy_box.yaml: flags met, then amount, "
    "then oldest); a rank, never a reason to drop a row",
}
DOCKET_FIELDS = ("docket_url", "case_filed_on", "documents_pulled", "satisfaction_date",
                 "execution_status", "last_enforcement_on", "last_docket_entry_on",
                 "priority")  # fmt: skip
_COLUMN_KEYS = {"header", "field", "values"}


def load_template(path: Path = TEMPLATE) -> list[dict[str, Any]]:
    """The intake template's columns in order, checked: a header each, never repeated; a
    field, where given, one of INTAKE_FIELDS; values, where given, a field's map to text."""
    data = yaml.safe_load(path.read_text())
    cols = data.get("columns") if isinstance(data, dict) else None
    if not isinstance(cols, list) or not cols:
        raise ValueError(f"{path}: columns must be a non-empty list")
    seen: set[str] = set()
    for c in cols:
        if not isinstance(c, dict) or set(c) - _COLUMN_KEYS:
            raise ValueError(f"{path}: a column takes only {sorted(_COLUMN_KEYS)}: {c!r}")
        head = c.get("header")
        if not isinstance(head, str) or not head.strip():
            raise ValueError(f"{path}: a column has no header: {c!r}")
        if head in seen:
            raise ValueError(f"{path}: header {head!r} is repeated")
        seen.add(head)
        field, values = c.get("field"), c.get("values")
        if field is not None and field not in INTAKE_FIELDS:
            raise ValueError(f"{path}: {head!r}: unknown field {field!r}")
        if values is not None and (
            field is None
            or not isinstance(values, dict)
            or not values
            or not all(isinstance(v, str) for v in values.values())
        ):
            raise ValueError(f"{path}: {head!r}: values must map a field's values to text")
    return cols


def _cell(value: Any, values: dict[str, str] | None) -> Any:
    if value is None or value == "" or value == []:
        return ""
    if values is not None:
        key = str(value).lower() if isinstance(value, bool) else str(value)
        return values.get(key, "")
    return value


def _flags(con: duckdb.DuckDBPyConnection, folder: Path) -> dict[tuple[str, str], set[str]]:
    """(key kind, id) -> names of the saved searches whose output lists that id."""
    keys = {"claim_uid": "claim", "judgment_uid": "claim", "person_id": "person",
            "debtor_party_id": "party", "parcel_uid": "parcel"}  # fmt: skip
    out: dict[tuple[str, str], set[str]] = {}
    for path in sorted((folder / "searches").glob("*.parquet")):
        con.execute("DROP VIEW IF EXISTS search_rows")
        _table(con, "search_rows", path)
        have = [r[0] for r in con.execute("DESCRIBE search_rows").fetchall()]
        for col in (k for k in keys if k in have):  # a name from `keys`, checked above
            sql = f"SELECT DISTINCT CAST({col} AS VARCHAR) FROM search_rows WHERE {col} IS NOT NULL"  # noqa: S608
            for (i,) in con.execute(sql).fetchall():
                out.setdefault((keys[col], i), set()).add(path.stem)
    return out


CLAIM_COLS = ("claim_kind", "released", "payoffs", "legal_form", "debt_kind", "claim_on", "amount",
              "court_level", "entry_method", "defendant_represented", "service_method",
              "served_on", "defendant_appeared", "case_type",
              "nature_of_suit", "debtor_party_kinds", "person_ids", "debtor_party_ids",
              "creditor_names", "source_id")  # fmt: skip


def _claims(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    """Every claim row of the run (is_claim), with the columns intake reads; a column an
    older run lacks is null."""
    have = {r[0] for r in con.execute("DESCRIBE claims").fetchall()}
    sel = ", ".join(c if c in have else f"NULL AS {c}" for c in CLAIM_COLS)
    cur = con.execute(f"SELECT claim_uid, {sel} FROM claims WHERE is_claim")  # noqa: S608
    names = [d[0] for d in cur.description]
    return {r[0]: dict(zip(names, r, strict=True)) for r in cur.fetchall()}


def creditor_class(debt_kind: str | None, names: list[str], gov_kinds: set[str],
                   public: str | None) -> str | None:  # fmt: skip
    """'government' when the source's creditors are all government bodies (the debt kind) or
    every creditor name matches the public obligor pattern; otherwise unknown (None)."""
    if debt_kind in gov_kinds:
        return "government"
    if names and public is not None and all(re.search(public, n.upper()) for n in names):
        return "government"
    return None


def _split(text: Any) -> list[str]:
    return [x for x in str(text or "").split("; ") if x]


def _bankruptcies(folder: Path) -> dict[str, list[dict[str, Any]]]:
    """person_id -> the run's name-matched bankruptcy cases (bankruptcy_flags.parquet), or
    nothing when the run read no bankruptcy source."""
    path = folder / "bankruptcy_flags.parquet"
    if not path.exists():
        return {}
    con = duckdb.connect()
    cur = con.execute("SELECT DISTINCT person_id, court_id, case_uid, chapter, filed_on, status "
                      "FROM read_parquet(?) ORDER BY filed_on, case_uid", [str(path)])  # fmt: skip
    names = [d[0] for d in cur.description]
    out: dict[str, list[dict[str, Any]]] = {}
    for r in cur.fetchall():
        rec = dict(zip(names, r, strict=True))
        out.setdefault(str(rec["person_id"]), []).append(rec)
    con.close()
    return out


def _review_parcels(con: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """Parcels the matcher matched at review grade (name with ZIP, county or a near address:
    equity.matching.resolve), by claim, each with its rule. Never counted as linked."""
    rows = con.execute(
        "SELECT instrument_uid, parcel_uid, rule_id FROM matches "
        "WHERE decision = 'review' AND parcel_uid IS NOT NULL "
        "ORDER BY instrument_uid, parcel_uid, rule_id").fetchall()  # fmt: skip
    out: dict[str, list[str]] = {}
    for uid, parcel, rule in rows:
        out.setdefault(str(uid), []).append(f"{parcel} ({rule})")
    return out


def _companies(con: duckdb.DuckDBPyConnection) -> defaultdict[str, dict[str, list[str]]]:
    """debtor party -> {entities, assets, property}: its auto-linked registry entities
    (asset registries apart, by ASSET_IDS) and the parcels they own, each as text."""
    out: defaultdict[str, dict[str, list[str]]] = defaultdict(
        lambda: {"entities": [], "assets": [], "property": []})  # fmt: skip

    rows = con.execute("""
        SELECT DISTINCT debtor_party_id, sos_id, business_name, rule_id,
               coalesce(ambiguous, false) FROM debtor_companies
        WHERE decision = 'auto' ORDER BY ALL""").fetchall()  # fmt: skip
    for party, sos_id, name, rule, ambiguous in rows:
        kind = next((k for p, k in ASSET_IDS.items() if str(sos_id).startswith(p)), None)
        text = (
            f"{name} [{sos_id}] ({rule}{', name shared by several entities' if ambiguous else ''})"
        )
        if kind:
            out[party]["assets"].append(f"{kind}: {text}")
        else:
            out[party]["entities"].append(text)
    rows = con.execute("""
        SELECT DISTINCT debtor_party_id, parcel_uid, owner_name, business_name, sos_id,
               parcel_value FROM debtor_company_parcels
        WHERE decision = 'auto' AND parcel_uid IS NOT NULL ORDER BY ALL""").fetchall()  # fmt: skip
    for party, parcel, owner, name, sos_id, value in rows:
        worth = f"value {float(value):.2f}" if value is not None else "no value loaded"
        out[party]["property"].append(f"{parcel} {owner} via {name} [{sos_id}] {worth}")
    return out


def intake_rows(
    con: duckdb.DuckDBPyConnection, folder: Path, sql_summary: str,
    min_amount: float = 0.0, county: str | None = None, lake: Path | None = None,
    mortgage_sources: list[str] | None = None, unstated: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:  # fmt: skip
    """One dict of INTAKE_FIELDS per claim of the run (released ones too), largest first.
    With `lake`, the claims' assignments are read from their sources' stored rows, and the
    lenders of the mortgages ahead from `mortgage_sources`. A lien ahead from an `unstated`
    source (a statistics file) is listed with no amount, not subtracted."""
    cols, data = _query(con, sql_summary, "", False, min_amount, county)
    claims = _claims(con)
    attrs, restricted = kind_attributes()
    gov_kinds = {k for k, a in attrs.items() if a.get("creditor") == "government"}
    public = dict(obligor_classes()).get("public")
    flags = _flags(con, folder)
    sources = sorted({c["source_id"] for c in claims.values() if c["source_id"]})
    assigned: dict[str, list[dict[str, Any]]] = {}
    if lake is not None and sources:
        holders.build(con, lake, sources, "intake_assignment")
        assigned = holders.by_claim(con, "intake_assignment")
    liens_ahead.build(con, assigned=set(assigned), unstated=unstated)
    if lake is not None and mortgage_sources:
        liens_ahead.lenders(con, lake, mortgage_sources)
    ahead = liens_ahead.by_claim(con)
    courts: dict[tuple[str, str], dict[str, Any]] = {}
    if lake is not None and data:  # only the claims written: a run can hold millions
        at = (cols.index("claim_uid"), cols.index("source_id"))
        con.execute("CREATE OR REPLACE TEMP TABLE ic_claims (claim_uid VARCHAR, source_id VARCHAR)")
        con.execute("INSERT INTO ic_claims SELECT unnest(?::VARCHAR[]), unnest(?::VARCHAR[])",
                    [[r[i] for r in data] for i in at])  # fmt: skip
        courts = intake_court.load(con, lake, sources, "ic_claims")
    vacated: set[tuple[str, str]] = set()  # ended by the court, not paid
    if lake is not None and sources:
        vacated = intake_court.vacated_unpaid(con, lake, sources)
    companies = _companies(con)
    homestead = {r[0] for r in con.execute(
        "SELECT DISTINCT subject_id FROM derived_fact "
        "WHERE fact = 'homestead_exemption_parcels' AND value_num > 0").fetchall()}  # fmt: skip
    bankrupt = _bankruptcies(folder)
    review = _review_parcels(con)
    shared = dict(con.execute("SELECT claim_uid, in_file FROM own_debtors").fetchall())
    by_person: dict[str, list[str]] = {}
    for uid, c in claims.items():
        for pid in c["person_ids"] or []:
            by_person.setdefault(pid, []).append(uid)
    rows = []
    for rec in (dict(zip(cols, r, strict=True)) for r in data):
        uid = rec["claim_uid"]
        c = claims.get(uid) or {k: None for k in CLAIM_COLS}
        if c["debt_kind"] in restricted:
            continue
        people, parties = c["person_ids"] or [], c["debtor_party_ids"] or []
        parcels = _split(rec["parcels"])
        hits = set(flags.get(("claim", uid), set()))
        for kind, ids in (("person", people), ("party", parties), ("parcel", parcels)):
            for i in ids:
                hits |= flags.get((kind, i), set())
        if c["released"]:
            hits.add("release_found")
        if c["payoffs"]:
            hits.add("payoffs_not_checked")
        links = holders.chain(assigned.get(uid, []))
        if links:
            hits.add("assignment_found")
        names = c["creditor_names"] or []
        kinds = set(c["debtor_party_kinds"] or [])
        prefix = str(c["source_id"] or "").split(".")[0]
        recorded = c["claim_kind"] == "instrument" and c["legal_form"] == "recorded_lien"
        on = c["claim_on"].isoformat() if c["claim_on"] else None
        others = sorted(
            {o for p in people for o in by_person.get(p, []) if o != uid},
            key=lambda o: (str(claims[o]["claim_on"] or ""), o))  # fmt: skip
        other_text = _listed([
            f"{', '.join(claims[o]['creditor_names'] or []) or 'creditor not named'} "
            f"{claims[o]['amount'] if claims[o]['amount'] is not None else 'amount not stated'} "
            f"{claims[o]['claim_on'] or 'date not stated'} "
            + ("vacated by the court" if (claims[o]["source_id"], o) in vacated
               else "release found" if claims[o]["released"]
               else claims[o]["payoffs"] or "no release found") + f" [{o}]"
            for o in others])  # fmt: skip
        case = [x for x in (c["case_type"], f"NOS {c['nature_of_suit']}"
                            if c["nature_of_suit"] else None) if x]  # fmt: skip
        la = ahead.get(uid) or {"liens": [], "values": []}
        bk = list({b["case_uid"]: b for p in people for b in bankrupt.get(p, [])}.values())
        court = courts.get((str(rec["source_id"]), uid)) or {}
        paid_in_court = c["claim_kind"] == "judgment" and court.get("satisfied")
        if court.get("satisfied"):  # the claim's own judgment, or the one a lien records
            hits.add("release_found")
        if court.get("satisfied") and not paid_in_court:
            hits.add("court_judgment_satisfied")
        if court.get("vacated"):
            hits.add("vacated")
        notes = [f"ref {c['source_id'] or rec['source_id']}:{uid}"]
        notes += court.get("notes") or []
        if uid in shared:
            notes.append(f"the court file names {shared[uid]} debtors on several judgments; this "
                         "row has only those the court prints on this one")  # fmt: skip
        if "court_judgment_satisfied" in hits:
            notes.append("the court shows the judgment this lien records satisfied "
                         f"{court['satisfied_on'] or 'with no date'}; no release of the lien "
                         "itself is loaded")  # fmt: skip
        notes += [c["payoffs"]] if c["payoffs"] else []
        notes += [f"people {'; '.join(people)}"] if people else []
        notes += [f"debtor parties {'; '.join(parties)}"] if parties else []
        if rec["holder_registry_status"]:
            notes.append(f"creditor registry {rec['holder_registry_status']}")
        if rec["contacts"]:
            notes.append(f"contacts {rec['contacts']} (last {rec['last_contact_on']})")
        if rec["reasons"]:
            notes.append(f"facts {rec['reasons']}")
        if review.get(uid):
            hits.add("property_review_match")
            notes.append("review-grade parcel matches, not linked (check before relying): "
                         + "; ".join(review[uid]))  # fmt: skip
        rows.append({
            "claim_uid": uid,
            "source_id": rec["source_id"],
            "state": prefix.upper() if len(prefix) == 2 and prefix != "us" else None,
            **{k: court.get(k) for k in ("county", "court_name", "case_number", "principal",
                                         "interest", "costs", "rate_pct", "rate_basis",
                                         "payments", "debtor_address", "guarantor",
                                         "joint_several")},
            "other_debtors": intake_court.other_debtors(court.get("obligors") or [],
                                                        rec["debtor_names"]),
            "court_level": c["court_level"],
            "case_type": "; ".join(case),
            "entry_date": on if c["claim_kind"] == "judgment" and not uid.startswith("writ:")
            else None,
            "entry_method": c["entry_method"],
            "service_method": c["service_method"],
            "served_on": c["served_on"],
            "defendant_appeared": True
            if c["defendant_represented"] or c["defendant_appeared"]
            else None,
            "assignments": "; ".join(holders.describe(x) for x in links),
            "assignment_count": len(links) or None,
            "holder_of_record": "; ".join(holders.holder_of_record(assigned.get(uid, []))),
            "creditor_names": "; ".join(names),
            "creditor_class": creditor_class(c["debt_kind"], names, gov_kinds, public),
            "attorney_names": rec["attorney_names"],
            "debtor_names": rec["debtor_names"],
            "debtor_kind": kinds.pop() if len(kinds) == 1 and kinds <= {"person", "org"}
            else None,
            "amount": rec["amount"],
            "amount_source": None,
            "nature_of_suit": c["nature_of_suit"],
            "bankruptcy": "name match (review)" if bk else None,
            "bankruptcy_case": "; ".join(f"{b['court_id']} {b['case_uid']}" for b in bk),
            "bankruptcy_chapter": "; ".join(str(b["chapter"]) for b in bk if b["chapter"]),
            "bankruptcy_filed": "; ".join(str(b["filed_on"]) for b in bk if b["filed_on"]),
            "bankruptcy_outcome": "; ".join(str(b["status"]) for b in bk if b["status"]),
            "satisfaction": "satisfied" if paid_in_court
            or (c["released"] and c["claim_kind"] == "instrument") else None,
            "lien_recorded": True if recorded else None,
            "first_lien_date": on if recorded else None,
            "parcels": rec["parcels"],
            "parcels_matched": rec["parcels_matched"],
            "homestead": True if homestead & set(people) else None,
            "liens_ahead": _listed([liens_ahead.describe(x) for x in la["liens"]]),
            "equity_behind": la.get("equity_recorded"),
            "equity_basis": liens_ahead.basis(la) if rec["parcels_matched"] else None,
            "entities": "; ".join(e for p in parties for e in companies[p]["entities"]),
            "entity_property": "; ".join(e for p in parties for e in companies[p]["property"]),
            "other_assets": "; ".join(e for p in parties for e in companies[p]["assets"]),
            "other_claims": other_text,
            "paid_another": True if any(
                claims[o]["released"] and (claims[o]["source_id"], o) not in vacated
                for o in others) else None,
            "claim_class": "commercial" if "commercial_judgments" in hits else None,
            "lead_flags": "; ".join(sorted(hits)),
            "notes": "; ".join(notes),
            **dict.fromkeys(DOCKET_FIELDS),
            "satisfaction_date": court.get("satisfied_on") if paid_in_court else None,
        })  # fmt: skip
    _note_repeats(rows)
    return rows


def _note_repeats(rows: list[dict[str, Any]]) -> None:
    """Say so on each row when one court file lists the same amount against the same debtor more
    than once: a court may list one debt twice, and the rows must not be added up unread."""
    same: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for r in rows:
        if r["case_number"] and r["amount"] is not None and r["debtor_names"]:
            same.setdefault((r["source_id"], r["county"], r["court_name"], r["case_number"],
                             r["amount"]), []).append(r)  # fmt: skip
    for rs in same.values():
        names = [set(_split(r["debtor_names"])) for r in rs]
        times = [sum(bool(a & b) for b in names) for a in names]
        for r, n in zip(rs, times, strict=True):
            if n > 1:
                r["notes"] += (
                    f"; the court file lists this amount against the same debtor {n} "
                    "times (one row each): it may be one debt, read the docket"
                )


def apply_screens(rows: list[dict[str, Any]], screens: intake_screen.Screens,
                  solvent: intake_screen.Solvent, keep: frozenset[str] = frozenset(),
                  dockets: dict[str, dict[str, Any]] | None = None,
                  big: big_creditors.BigCreditors | None = None,
                  as_of: dt.date | None = None,
                  periods: dict[str, dict[str, Any]] | None = None,
                  ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:  # fmt: skip
    """(kept rows, screened-out rows) after config/intake_screens.yaml. A screened-out row
    carries `excluded_because`; a row kept despite a reason (`keep`) shows it in lead_flags.
    Every row's amount, amount source, flags and class follow the screen's verdict.

    A statistics-file row whose pulled docket (`dockets`, equity.intake_docket) holds a
    judgment entry is filled from the docket and is no longer statistics_only; its docket's
    defendants are screened in place of the file's cut names. Any pulled docket's full party
    names are screened again; one that holds no judgment is flagged docket_no_judgment (or
    docket_none_held), and one whose entries say a class action settled is class_settlement.
    A docket satisfied on or after its latest judgment entry is satisfied_after_judgment; any
    other satisfaction entry (earlier, partial, a motion) is flagged satisfaction_entry.
    Every judgment's entry date is checked against its state's confirmed enforcement period
    (`periods`, config/sol.yaml): flagged, never screened out. `fjc_figure` keeps the file's
    figure, which ranks the docket queue."""
    as_of = as_of or dt.datetime.now(dt.UTC).date()
    periods = intake_screen.enforcement_periods() if periods is None else periods
    kept, out = [], []
    for r in rows:
        stats = r["source_id"] in screens.statistics_sources
        r["fjc_figure"] = r["amount"] if stats else None
        facts = intake_docket.facts_for(r, dockets) if stats and dockets else None
        backed = intake_docket.has_judgment(facts)
        if facts is not None and backed:
            r["amount"] = None  # the file's figure is not the award
            intake_docket.merge(r, facts)
        docket_amount = (r["amount"], r.get("amount_source"))
        v = intake_screen.screen(r, screens, solvent, big)
        if backed:
            v.reasons[:] = [x for x in v.reasons if x != "statistics_only"]
            v.flags[:] = [x for x in v.flags if x not in ("needs_docket", "name_cut")]
            v.amount, v.amount_source = docket_amount
        elif facts is not None:
            v.notes.append(f"docket pulled ({facts.get('status')}): no judgment entry held")
            none = facts.get("status") != "found" or not facts.get("entries_held")
            v.flags.append("docket_none_held" if none else "docket_no_judgment")
        if facts is not None:
            debtors, creditors = intake_docket.sides(facts)
            nos = str(r.get("nature_of_suit") or "")
            again = intake_screen.name_checks(debtors, creditors, nos, screens, solvent, big)
            for x in again.reasons:
                if x not in v.reasons:
                    v.reasons.append(x)
                    v.notes.extend(f"docket names: {n}" for n in again.notes)
            v.flags.extend(x for x in again.flags if x not in v.flags)
            done = intake_docket.paid(facts)
            if done:
                v.reasons.append("satisfied_after_judgment")
                v.notes.append("satisfied on or after the latest judgment entry: " + "; ".join(
                    f"#{e['entry'] or '?'} {e['date']}" for e in done))  # fmt: skip
            if intake_docket.unpaid_satisfactions(facts):
                v.flags.append("satisfaction_entry")  # read it: an earlier or partial one
            settled = intake_docket.class_settlement(facts)
            if settled:
                v.reasons.append("class_settlement")
                v.notes.append("class action settled: " + "; ".join(
                    f"#{e['entry'] or '?'} {e['date']}" for e in settled))  # fmt: skip
        if r.get("entry_date"):  # set for court judgments only
            state = r.get("state") or intake_docket.federal_state(r)
            age = intake_screen.enforcement_flag(state, r["entry_date"], as_of, periods)
            if age:  # an unset period is a note only: most states have none yet
                v.flags.extend(x for x in (age[0],) if x == "past_enforcement_period")
                v.notes.append(age[1])
        r["amount"], r["amount_source"] = v.amount, v.amount_source
        if "consumer_creditor" in v.flags and r["claim_class"] is None:
            r["claim_class"] = "consumer"
        blocking = [x for x in v.reasons if x in screens.exclude and x not in keep]
        flags = [*_split(r["lead_flags"]), *v.flags,
                 *(x for x in v.reasons if x not in blocking)]  # fmt: skip
        r["lead_flags"] = "; ".join(sorted(set(flags)))
        r["notes"] = "; ".join([*_split(r["notes"]), *v.notes])
        if blocking:
            r["excluded_because"] = "; ".join(blocking)
            out.append(r)
        else:
            kept.append(r)
    return kept, out


def _write_intake(path: Path, cols: list[dict[str, Any]], rows: list[dict[str, Any]],
                  header: bool, lead: tuple[str, str] | None = None) -> None:  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        if header:
            w.writerow(([lead[0]] if lead else []) + [c["header"] for c in cols])
        for r in rows:
            w.writerow(([r[lead[1]]] if lead else [])
                       + [_cell(r[c["field"]], c.get("values")) if c.get("field") else ""
                          for c in cols])  # fmt: skip


def excluded_path(out: Path) -> Path:
    """Where intake writes the rows its screens took out of `out`."""
    return out.with_name(f"{out.stem}_excluded{out.suffix}")


def _fill_liens(rows: list[dict[str, Any]], index: Path) -> int:
    """Liens ahead from the search index's lien stack (equity.intake_liens)."""
    if not index.exists():
        raise FileNotFoundError(f"no search index at {index}")
    con = duckdb.connect(index.as_posix(), read_only=True)
    try:
        n = intake_liens.fill(rows, lambda p: forensic.priority_stack(con, p))
    finally:
        con.close()
    for r in rows:
        if r.get("net_equity"):
            net = f"net of liens ahead: {r['net_equity']}"
            r["equity_basis"] = "; ".join(x for x in (r["equity_basis"], net) if x)
    return n


def queue_path(out: Path) -> Path:
    """Where intake writes the statistics-file rows whose dockets to pull, in pull order."""
    return out.with_name(f"{out.stem}_docket_queue{out.suffix}")


def intake(run: str, out: Path, *, derived: Path = DERIVED, lake: Path = LAKE,
           min_amount: float = 0.0, county: str | None = None,
           registry: list[str] | None = None, log: Path = CONTACT_LOG,
           template: Path = TEMPLATE, header: bool = True,
           mortgage_sources: list[str] | None = None,
           screens: Path = intake_screen.CONFIG, keep: frozenset[str] = frozenset(),
           dockets: Path = intake_docket.DOCKETS, box: Path = buy_box.CONFIG,
           index: Path | None = None,
           report: dict[str, Any] | None = None) -> int:  # fmt: skip
    """Write the run's claims in the intake template's columns to `out` as CSV, after the
    intake screens, in buy-box order; the rows they take out go to excluded_path(out) with
    the reason first. Rows out only for being statistics-file rows go, in buy-box order by
    the file's figure, to queue_path(out) for `equity.docket_pull pull --intake`. Lenders of
    the mortgages ahead are read from `mortgage_sources` (default: the run's state's recorder
    sources in resolve.STATES). Returns the main sheet's row count; `report` (if given) gets
    the counts per reason, the docket-backed and queued counts and the screen registries the
    lake lacked."""
    cols = load_template(template)
    sc = intake_screen.load(screens)
    bb = buy_box.load(box)
    folder = derived / run.lower()
    con, sql_summary = _open(folder, lake, registry or [], log)
    if mortgage_sources is None:
        mortgage_sources = list(STATES.get(run.upper(), {}).get("mortgages", []))
    rows = intake_rows(
        con, folder, sql_summary, min_amount, county, lake, mortgage_sources, sc.statistics_sources
    )
    solvent = intake_screen.solvent_names(lake, sc)
    big = big_creditors.load(cut_at=sc.name_cut_length)
    kept, dropped = apply_screens(rows, sc, solvent, keep, intake_docket.load_facts(dockets), big)
    stats = frozenset(sc.statistics_sources)
    kept = buy_box.rank(kept, bb, stats)
    stacked = _fill_liens(kept, index) if index is not None else 0
    for r in kept:
        r["notes"] = "; ".join(x for x in (f"buy box {r['buy_box']}", r["notes"]) if x)
    queue = buy_box.rank([r for r in dropped if r["excluded_because"] == "statistics_only"],
                         bb, stats, amount=lambda r: r.get("fjc_figure"))  # fmt: skip
    _write_intake(out, cols, kept, header)
    _write_intake(excluded_path(out), cols, dropped, header, ("Excluded because",
                                                             "excluded_because"))  # fmt: skip
    _write_intake(queue_path(out), cols, queue, header, ("Pull order", "priority"))
    if report is not None:
        counts: dict[str, int] = {}
        for r in dropped:
            for x in _split(r["excluded_because"]):
                counts[x] = counts.get(x, 0) + 1
        backed = sum("docket_pulled" in _split(r["lead_flags"]) for r in kept)
        report.update(liens_checked=stacked if index is not None else "no --index")
        report.update(excluded=len(dropped), reasons=counts, not_checked=solvent.missing,
                      out_excluded=excluded_path(out).as_posix(), docket_backed=backed,
                      docket_queue=len(queue), out_queue=queue_path(out).as_posix())  # fmt: skip
    return len(kept)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.lead_export")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export", help="unpaid claims of a run as CSV")
    ex.add_argument("--run", required=True, help="a match run, e.g. NY")
    ex.add_argument("--min-amount", type=float, default=0.0)
    ex.add_argument("--county", help="5-digit county FIPS of a matched parcel")
    ex.add_argument("--search", help="only claims this saved search's output lists")
    ex.add_argument("--registry", action="append", help="registry source for holder addresses")
    ex.add_argument("--out", type=Path, help="CSV path (default under data/derived/<run>/)")
    ex.add_argument("--index", type=Path, help="search index for parcel context columns "
                    "(data/search_index.duckdb); off by default")  # fmt: skip
    ex.add_argument("--derived", type=Path, default=DERIVED)
    ex.add_argument("--lake", type=Path, default=LAKE)
    it = sub.add_parser("intake", help="a run's claims in the buyer's intake template")
    it.add_argument("--run", required=True, help="a match run, e.g. NY")
    it.add_argument("--min-amount", type=float, default=0.0)
    it.add_argument("--county", help="5-digit county FIPS of a matched parcel")
    it.add_argument("--registry", action="append", help="registry source for holder status")
    it.add_argument("--out", type=Path, help="CSV path (default under data/derived/<run>/)")
    it.add_argument("--no-header", action="store_true", help="rows only, to paste under the "
                    "sheet's own header")  # fmt: skip
    it.add_argument("--template", type=Path, default=TEMPLATE)
    it.add_argument("--keep", action="append", default=[], choices=intake_screen.REASONS,
                    help="keep this screen reason's rows in the main sheet, flagged")  # fmt: skip
    it.add_argument("--index", type=Path, help="search index for liens ahead "
                    "(data/search_index.duckdb)")  # fmt: skip
    it.add_argument("--dockets", type=Path, default=intake_docket.DOCKETS,
                    help="equity.docket_pull's output folder")  # fmt: skip
    it.add_argument("--derived", type=Path, default=DERIVED)
    it.add_argument("--lake", type=Path, default=LAKE)
    lg = sub.add_parser("log", help="the private contact log")
    lsub = lg.add_subparsers(dest="log_cmd", required=True)
    add = lsub.add_parser("add")
    add.add_argument("--claim", required=True)
    add.add_argument("--channel", required=True, help="phone, mail, email, visit ...")
    add.add_argument("--note", default="")
    ls = lsub.add_parser("list")
    ls.add_argument("--claim")
    args = ap.parse_args(argv)
    if args.cmd == "log":
        if args.log_cmd == "add":
            print(json.dumps(add_contact(args.claim, args.channel, args.note)))
        else:
            for r in read_log():
                if args.claim is None or r["claim_uid"] == args.claim:
                    print(json.dumps(r))
        return 0
    today = dt.datetime.now(dt.UTC).date().isoformat()
    if args.cmd == "intake":
        out = args.out or args.derived / args.run.lower() / "exports" / f"intake_{today}.csv"
        try:
            report: dict[str, Any] = {}
            n = intake(args.run, out, derived=args.derived, lake=args.lake,
                       min_amount=args.min_amount, county=args.county, registry=args.registry,
                       template=args.template, header=not args.no_header,
                       keep=frozenset(args.keep), dockets=args.dockets, index=args.index,
                       report=report)  # fmt: skip
        except (FileNotFoundError, ValueError) as e:
            print(e, file=sys.stderr)
            return 1
        print(json.dumps({"run": args.run.upper(), "rows": n, "out": out.as_posix(), **report}))
        return 0
    out = args.out or args.derived / args.run.lower() / "exports" / f"leads_{today}.csv"
    try:
        n = export(args.run, out, derived=args.derived, lake=args.lake,
                   min_amount=args.min_amount, county=args.county, search=args.search,
                   registry=args.registry, index=args.index)  # fmt: skip
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print(json.dumps({"run": args.run.upper(), "rows": n, "out": out.as_posix()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
