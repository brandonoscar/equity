"""Chain of title from the deed indexes: who held a parcel, from when to when, by the recorded
DEEDs of one source. Exact rules, no AI, no opinion words (docs/definitions.md "Chain of title").

    uv run python -m equity.chain_of_title lake                     # every lake source with deeds
    uv run python -m equity.chain_of_title lake --source fl.putnam.or
    uv run python -m equity.chain_of_title subtypes                 # deed subtypes the configs give

Rule chain_of_title.deed_chain, version 1. One chain per parcel and source: the source's DEED
instruments tied to the parcel (instrument_parcel), with a recording date, in recording order.
  * Order: recording date, then, among deeds recorded the same day, a deed whose grantor has a
    grantee's name of another of them comes after it (A to B, then B to C), then instrument_uid.
    The index has no time of day, so that is the only same-day order the records give.
  * Each deed opens a period for every grantee it names (party, name as printed), from its
    recording date, and closes the periods the previous deed of the chain opened on its own
    recording date (valid_to; open when no later deed is loaded). A deed is read as conveying
    the parcel: a conveyance of part of an interest is not marked in the index, so it closes the
    earlier holders' periods too. A deed that names no grantee opens no period.
  * owner_seq numbers the grantees of the deeds recorded on one day (deed order, then name), so
    a source's (parcel, owner_seq, valid_from) is unique, as the ownership_period table needs.
  * Names are compared on the chain key: the printed name with the tenancy and marital tags
    (equity.matching.names.TAGS: JTWROS, H/W, ET UX, L/E ...) removed, then name_key. A name the
    index flags placeholder or withheld counts as no name.
  * deed_subtype: what the recorder's own code table calls the code (config/recorders/), read by
    DEED_SUBTYPES; NULL when the label names no kind ("DEED", "TRANSFER") or the source has no
    code table. tenancy: the form of ownership the grantee string literally prints
    (equity.matching.names.TENANCY); NULL when it prints none.

Facts (rule chain_of_title.<fact>, version 1), in derived_fact's columns:
  deed_grantor_not_prior_grantee  deed x previous deed: yes when no grantor's chain key is a
                                  grantee chain key of the previous deed of the chain, no when
                                  one is; no row when either names nobody
  grantor_prior_conveyance_days   deed x earlier deed: days from the latest earlier deed of the
                                  chain granted by a grantor of this deed (same chain key) to
                                  this deed, when no deed from that earlier one up to this one
                                  names the grantor as grantee (no reacquisition in the chain)
  deed_co_owners_changed          deed x previous deed: 'added', 'removed' or
                                  'added_and_removed' when the two deeds' grantee chain keys
                                  share at least one name and differ; no row otherwise
  chain_owner_unknown             deed x parcel: yes when the deed names no grantee with a name
                                  (the chain names no holder from it to the next deed)
  parcel_no_deed_loaded           parcel: yes when the parcel has no dated DEED in the index and
                                  its county (five-digit prefix) has at least one; cites the
                                  parcel's records, there being no deed to cite
as_of: the latest recording date in the deed's chain (for parcel_no_deed_loaded, in the
county), so a re-run on the same rows gives the same facts. Citations: source_id:instrument_uid.

Where they live: the search index stores `ownership_periods` and `chain_facts` (compact, per
state chunk; equity.search_index.STORED_VIEWS) and `lake` writes the periods to the lake as
ownership_period rows (data/lake/<source>/ownership_period/deed_chain.parquet), each carrying
its opening deed's provenance, and its facts as derived_fact rows (V0058;
data/lake/<source>/derived_fact/deed_chain.parquet) but for parcel_no_deed_loaded, which needs
the county's parcel roll (index only).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable, Iterator, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.matching.names import TAGS
from equity.matching.resolve import tenancy_sql

RULE_ID = "chain_of_title.deed_chain"
RULE_VERSION = "1"
LAKE = Path("data/lake")
LAKE_FILE = "deed_chain.parquet"
FACTS = ("deed_grantor_not_prior_grantee", "grantor_prior_conveyance_days",
         "deed_co_owners_changed", "chain_owner_unknown", "parcel_no_deed_loaded")  # fmt: skip

# A deed's kind as its recorder's code table names it, first match wins (upper-cased label).
# Each is the words the label prints; a label that prints none of them gets no subtype.
DEED_SUBTYPES: tuple[tuple[str, str], ...] = (
    ("without_warranty", r"\b(W/O|WITHOUT|NO)\s+WARRANTY\b"),
    ("special_warranty", r"\bSPECIAL\s+WARRANTY\b"),
    ("limited_warranty", r"\bLIMITED\s+WARRANTY\b"),
    ("warranty", r"\bWARRANTY\b"),
    ("quitclaim", r"\bQUIT\s*-?\s*CLAIM\b|\bQUITCLAIMS?\b"),
    ("grant", r"\bGRANT\s+DEED\b"),
    ("bargain_and_sale", r"\bBARGAIN\s+(AND|&)\s+SALE\b"),
    ("trustee", r"\bTRUSTEE'?S?\s+DEED\b"),
    ("sheriff", r"\bSHERIFF'?S?\b"),
    ("tax", r"\bTAX\s+(SALE\s+)?DEED\b"),
    ("certificate_of_title", r"\bCERTIFICATE\s+OF\s+TITLE\b"),
    ("in_lieu_of_foreclosure", r"\bIN\s+LIEU\s+OF\s+FORECLOSURE\b"),
    ("foreclosure", r"\bFORECLOSURE\b"),
    ("in_rem", r"\bIN\s+REM\b"),
    ("correction", r"\bCORRECT(ION|IVE)?\b|\bCORR\b"),
    ("confirmatory", r"\bCONFIRMATORY\b"),
    ("gift", r"\bGIFT\b"),
    ("donation", r"\bDONATION\b"),
    ("life_estate", r"\bLIFE\s+ESTATE\b"),
    ("partition", r"\bPARTITION\b"),
    ("survivorship", r"\bSURVIVORSHIP\b"),
    ("bankruptcy", r"\bBANKRUPTCY\b"),
    ("from_estate", r"\bFROM\s+ESTATE\b"),
    ("condemnation", r"\bCONDEMNATION\b"),
    ("court_order", r"\bCOURT\s+ORDER\b"),
    ("adverse_possession", r"\bADVERSE\s+POSSESSION\b"),
    ("timeshare", r"\bTIMESHARE\b"),
)
_SUBTYPES = [(tag, re.compile(pat)) for tag, pat in DEED_SUBTYPES]
# Recorder configs whose file name is not the source_id they load (the others carry a
# source_id key or are named after it).
CONFIG_SOURCES = {
    "ny.nyc.acris": ("ny.nyc.acris.real",),
    "ky.fayette.recorder": ("ky.fayette.recorder_index", "ky.fayette.recorder_daily_notebook"),
}


def deed_subtype(label: str | None) -> str | None:
    """The deed kind a recorder's label for a code prints (DEED_SUBTYPES), or None."""
    s = " ".join((label or "").upper().split())
    return next((tag for tag, pat in _SUBTYPES if pat.search(s)), None)


def _deed_codes(node: Any) -> Iterator[tuple[str, str]]:
    """(code, label) of every code a recorder config maps to doc_type DEED, wherever its code
    table sits: a mapping of code -> {doc_type: DEED, desc|name|description: label}."""
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, dict) and v.get("doc_type") == "DEED":
                label = v.get("desc") or v.get("name") or v.get("description") or k
                yield str(k), str(label)
            else:
                yield from _deed_codes(v)
    elif isinstance(node, list):
        for v in node:
            yield from _deed_codes(v)


def subtypes(config_dir: Path | None = None) -> list[dict[str, str]]:
    """Every (source_id, doc_type_raw) a recorder config names a deed kind for: the code and,
    where the config gives one, its label (adapters store one or the other as doc_type_raw).
    A code's own entry wins over another code's label."""
    rows: dict[tuple[str, str], dict[str, str]] = {}
    labels: dict[tuple[str, str], dict[str, str]] = {}
    folder = (config_dir or CONFIG_DIR) / "recorders"
    for path in sorted(folder.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        stem = path.stem
        sources = CONFIG_SOURCES.get(stem) or (str(data.get("source_id") or stem),)
        for code, label in _deed_codes(data):
            kind = deed_subtype(label)
            if kind is None:
                continue
            for sid in sources:
                row = {"source_id": sid, "deed_subtype": kind, "label": label,
                       "config": str(path.relative_to(folder.parent))}  # fmt: skip
                rows.setdefault((sid, code), {**row, "doc_type_raw": code})
                labels.setdefault((sid, label), {**row, "doc_type_raw": label})
    for key, row in labels.items():
        rows.setdefault(key, row)
    return [rows[k] for k in sorted(rows)]


def sync_subtypes(con: duckdb.DuckDBPyConnection, config_dir: Path | None = None) -> int:
    """Refill the index's deed_subtypes table from the recorder configs (read at build time,
    like restricted_sources, so a config change needs no re-index)."""
    con.execute("CREATE TABLE IF NOT EXISTS deed_subtypes (source_id VARCHAR, doc_type_raw "
                "VARCHAR, deed_subtype VARCHAR, label VARCHAR, config VARCHAR)")  # fmt: skip
    con.execute("DELETE FROM deed_subtypes")
    rows = subtypes(config_dir)
    if rows:
        con.executemany("INSERT INTO deed_subtypes VALUES (?, ?, ?, ?, ?)",
                        [[r["source_id"], r["doc_type_raw"], r["deed_subtype"], r["label"],
                          r["config"]] for r in rows])  # fmt: skip
    return len(rows)


def _macros() -> str:
    tags = TAGS.pattern.replace("'", "''")
    tenancy = tenancy_sql("n.raw_name")
    return f"""
-- The deeds of each (parcel, source) chain, in chain order (equity.chain_of_title).
CREATE OR REPLACE MACRO chain_deeds_for(ct_pfx) AS TABLE
WITH lots AS (
    SELECT DISTINCT source_id, instrument_uid, parcel_uid FROM instrument_parcels
    WHERE starts_with(parcel_uid, ct_pfx)
), deeds AS (
    SELECT DISTINCT l.parcel_uid, i.source_id, i.instrument_uid, i.recorded_on,
           i.doc_type_raw, i.consideration
    FROM lots l JOIN instruments i USING (source_id, instrument_uid)
    WHERE i.doc_type = 'DEED' AND i.recorded_on IS NOT NULL
), docs AS (
    SELECT DISTINCT source_id, instrument_uid FROM deeds
), parties AS (
    SELECT DISTINCT p.source_id, p.instrument_uid, p.role, p.party_id, n.raw_name,
           name_key(regexp_replace(upper(coalesce(n.raw_name, '')), '{tags}', ' ', 'g')) AS ckey,
           {tenancy} AS tenancy,
           coalesce(n.name_flag, '') NOT IN ('placeholder', 'withheld') AS usable
    FROM instrument_parties p JOIN docs USING (source_id, instrument_uid)
    JOIN names n USING (source_id, party_id)
    WHERE p.role IN ('grantor', 'grantee')
), per_deed AS (
    SELECT d.parcel_uid, d.source_id, d.instrument_uid, d.recorded_on, d.doc_type_raw,
           d.consideration,
           coalesce(list_sort(list_distinct(list(p.ckey) FILTER (WHERE p.role = 'grantor'
               AND p.usable AND p.ckey <> ''))), []::VARCHAR[]) AS grantor_keys,
           coalesce(list_sort(list_distinct(list(p.ckey) FILTER (WHERE p.role = 'grantee'
               AND p.usable AND p.ckey <> ''))), []::VARCHAR[]) AS grantee_keys,
           count(p.party_id) FILTER (WHERE p.role = 'grantee'
               AND NOT (p.usable AND p.ckey <> '')) AS unnamed_grantees,
           coalesce(list({{'party_id': p.party_id, 'raw_name': p.raw_name, 'ckey': p.ckey,
                           'tenancy': p.tenancy}} ORDER BY p.raw_name, p.party_id)
                    FILTER (WHERE p.role = 'grantee'), []) AS grantees
    FROM deeds d LEFT JOIN parties p USING (source_id, instrument_uid)
    GROUP BY d.parcel_uid, d.source_id, d.instrument_uid, d.recorded_on, d.doc_type_raw,
             d.consideration
), same_day AS (
    SELECT a.parcel_uid, a.source_id, a.instrument_uid,
           bool_or(list_has_any(a.grantor_keys, b.grantee_keys)) AS after_same_day
    FROM per_deed a JOIN per_deed b
      ON a.parcel_uid = b.parcel_uid AND a.source_id = b.source_id
     AND a.recorded_on = b.recorded_on AND a.instrument_uid <> b.instrument_uid
    GROUP BY a.parcel_uid, a.source_id, a.instrument_uid
), ordered AS (
    SELECT d.*, coalesce(s.after_same_day, false) AS after_same_day, t.deed_subtype
    FROM per_deed d LEFT JOIN same_day s USING (parcel_uid, source_id, instrument_uid)
    LEFT JOIN deed_subtypes t ON t.source_id = d.source_id AND t.doc_type_raw = d.doc_type_raw
)
SELECT *, row_number() OVER w AS seq,
       lag(instrument_uid) OVER w AS prev_uid, lag(grantee_keys) OVER w AS prev_grantee_keys,
       lead(instrument_uid) OVER w AS next_uid, lead(recorded_on) OVER w AS next_on,
       max(recorded_on) OVER (PARTITION BY parcel_uid, source_id) AS chain_last_on
FROM ordered
WINDOW w AS (PARTITION BY parcel_uid, source_id
             ORDER BY recorded_on, after_same_day, instrument_uid);

-- One period per grantee of each deed of a chain: valid_from its deed, valid_to the next deed.
CREATE OR REPLACE MACRO ownership_periods_for(ct_pfx) AS TABLE
WITH g AS (
    SELECT parcel_uid, source_id, instrument_uid, seq, recorded_on, next_on, next_uid,
           doc_type_raw, deed_subtype, consideration, len(grantee_keys) AS grantee_names,
           unnamed_grantees, unnest(grantees) AS g
    FROM chain_deeds_for(ct_pfx)
)
SELECT parcel_uid, source_id, g.party_id AS party_id, g.raw_name AS raw_name,
       g.ckey AS name_key,
       row_number() OVER (PARTITION BY parcel_uid, source_id, recorded_on
                          ORDER BY seq, g.raw_name, g.party_id) AS owner_seq,
       recorded_on AS valid_from, next_on AS valid_to, instrument_uid AS opened_by,
       next_uid AS closed_by, seq AS deed_seq, grantee_names, unnamed_grantees,
       doc_type_raw, deed_subtype, g.tenancy AS tenancy, consideration AS sale_price,
       '{RULE_ID}' AS rule_id, '{RULE_VERSION}' AS rule_version
FROM g;

-- The chain facts (equity.chain_of_title docstring), in derived_fact's columns.
CREATE OR REPLACE MACRO chain_facts_for(ct_pfx) AS TABLE
WITH d AS (
    FROM chain_deeds_for(ct_pfx)
), base AS (
    SELECT parcel_uid, source_id, instrument_uid, seq, recorded_on, chain_last_on,
           grantor_keys, grantee_keys, prev_uid, prev_grantee_keys,
           source_id || ':' || instrument_uid AS ref, source_id || ':' || prev_uid AS prev_ref
    FROM d
), gap AS (
    SELECT parcel_uid, source_id, 'instrument' AS subject_kind, instrument_uid AS subject_id,
           'instrument' AS related_kind, prev_uid AS related_id,
           'deed_grantor_not_prior_grantee' AS fact, NULL::DOUBLE AS value_num,
           NOT list_has_any(grantor_keys, prev_grantee_keys) AS value_bool,
           NULL::VARCHAR AS value_text, chain_last_on AS as_of, [ref, prev_ref] AS citations
    FROM base
    WHERE prev_uid IS NOT NULL AND len(grantor_keys) > 0 AND len(prev_grantee_keys) > 0
), co AS (
    SELECT parcel_uid, source_id, 'instrument' AS subject_kind, instrument_uid AS subject_id,
           'instrument' AS related_kind, prev_uid AS related_id,
           'deed_co_owners_changed' AS fact, NULL::DOUBLE AS value_num,
           NULL::BOOLEAN AS value_bool,
           CASE WHEN list_has_all(grantee_keys, prev_grantee_keys) THEN 'added'
                WHEN list_has_all(prev_grantee_keys, grantee_keys) THEN 'removed'
                ELSE 'added_and_removed' END AS value_text,
           chain_last_on AS as_of, [ref, prev_ref] AS citations
    FROM base
    WHERE prev_uid IS NOT NULL AND len(grantee_keys) > 0 AND len(prev_grantee_keys) > 0
      AND list_has_any(grantee_keys, prev_grantee_keys) AND grantee_keys <> prev_grantee_keys
), gk AS (
    SELECT parcel_uid, source_id, seq, instrument_uid, recorded_on, chain_last_on, ref,
           unnest(grantor_keys) AS ckey
    FROM base
), ek AS (
    SELECT parcel_uid, source_id, seq, unnest(grantee_keys) AS ckey FROM base
), seen AS (  -- per name and deed: the last earlier deed it granted, and the last it received.
    -- Windows, not a self-join: Illinois ran out of 12 GB of disk, now 4 seconds
    SELECT *, max(gave) OVER w AS prior_seq, max(got) OVER w AS last_got
    FROM (SELECT *, seq AS gave, NULL::BIGINT AS got FROM gk
          UNION ALL BY NAME SELECT *, seq AS got FROM ek)
    WINDOW w AS (PARTITION BY parcel_uid, source_id, ckey
                 ORDER BY seq RANGE BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
), prior AS (  -- granted before, and not received since (the earlier deed itself included)
    SELECT DISTINCT parcel_uid, source_id, instrument_uid, recorded_on, chain_last_on, ref,
           ckey, prior_seq
    FROM seen
    WHERE gave IS NOT NULL AND prior_seq IS NOT NULL
      AND (last_got IS NULL OR last_got < prior_seq)
), again AS (
    SELECT DISTINCT p.parcel_uid, p.source_id, 'instrument' AS subject_kind,
           p.instrument_uid AS subject_id, 'instrument' AS related_kind,
           b.instrument_uid AS related_id, 'grantor_prior_conveyance_days' AS fact,
           date_diff('day', b.recorded_on, p.recorded_on)::DOUBLE AS value_num,
           NULL::BOOLEAN AS value_bool, NULL::VARCHAR AS value_text,
           p.chain_last_on AS as_of, [p.ref, b.ref] AS citations
    FROM prior p JOIN base b
      ON b.parcel_uid = p.parcel_uid AND b.source_id = p.source_id AND b.seq = p.prior_seq
), unk AS (
    SELECT parcel_uid, source_id, 'instrument' AS subject_kind, instrument_uid AS subject_id,
           'parcel' AS related_kind, parcel_uid AS related_id, 'chain_owner_unknown' AS fact,
           NULL::DOUBLE AS value_num, true AS value_bool, NULL::VARCHAR AS value_text,
           chain_last_on AS as_of, [ref] AS citations
    FROM base WHERE len(grantee_keys) = 0
), county AS (
    SELECT left(parcel_uid, 5) AS fips, max(recorded_on) AS last_on FROM base GROUP BY 1
), nod AS (
    SELECT p.parcel_uid, min(p.source_id) AS source_id, 'parcel' AS subject_kind,
           p.parcel_uid AS subject_id, NULL::VARCHAR AS related_kind,
           NULL::VARCHAR AS related_id, 'parcel_no_deed_loaded' AS fact,
           NULL::DOUBLE AS value_num, true AS value_bool, NULL::VARCHAR AS value_text,
           c.last_on AS as_of,
           list(DISTINCT p.source_id || ':' || p.parcel_uid
                ORDER BY p.source_id || ':' || p.parcel_uid) AS citations
    FROM parcels p JOIN county c ON c.fips = left(p.parcel_uid, 5)
    WHERE starts_with(p.parcel_uid, ct_pfx)
      AND p.parcel_uid NOT IN (SELECT parcel_uid FROM base)
    GROUP BY p.parcel_uid, c.last_on
), facts AS (
    FROM gap UNION ALL BY NAME FROM co UNION ALL BY NAME FROM again
    UNION ALL BY NAME FROM unk UNION ALL BY NAME FROM nod
)
SELECT parcel_uid, source_id, 'chain_of_title.' || fact AS rule_id,
       '{RULE_VERSION}' AS rule_version, subject_kind, subject_id, related_kind, related_id,
       fact, value_num, value_bool, NULL::DATE AS value_date, value_text, as_of, citations
FROM facts;
"""  # noqa: S608 - only module constants are interpolated


MACROS = _macros()


# --- reading the stored chain (search index) ---------------------------------------------------


def _in(values: Iterable[str]) -> str:
    vals = sorted({v for v in values if v is not None})
    if not vals:
        return "(NULL)"
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in vals) + ")"


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _read(con: duckdb.DuckDBPyConnection, table: str, macro: str, uids: Iterable[str],
          order: str) -> list[dict[str, Any]] | None:  # fmt: skip
    """Rows of these parcels from the stored table when compact built it, else from its macro,
    one parcel at a time (the macro narrowed to ids starting with the parcel's); None when the
    index has neither (built before this module). The macro alone cannot tell
    parcel_no_deed_loaded (it needs the county's other deeds): the stored table only."""
    have = {str(r[0]) for r in con.execute(
        "SELECT table_name FROM duckdb_tables() UNION ALL "
        "SELECT function_name FROM duckdb_functions() WHERE function_type = 'table_macro'"
    ).fetchall()}  # fmt: skip
    want = sorted({u for u in uids if u is not None})
    if table in have:
        return _rows(con, f"SELECT * FROM {table} WHERE parcel_uid IN {_in(want)} "  # noqa: S608
                          f"ORDER BY {order}")  # fmt: skip
    if macro not in have:
        return None
    out: list[dict[str, Any]] = []
    for uid in want:
        lit = "'" + uid.replace("'", "''") + "'"
        out += _rows(con, f"SELECT * FROM {macro}({lit}) WHERE parcel_uid = {lit} "  # noqa: S608
                          f"ORDER BY {order}")  # fmt: skip
    return out


def periods(con: duckdb.DuckDBPyConnection, uids: Iterable[str]) -> list[dict[str, Any]] | None:
    """The ownership periods of these parcels (every source's chain), oldest first; None when
    the index has no chain (built before it existed)."""
    return _read(con, "ownership_periods", "ownership_periods_for", uids,
                 "parcel_uid, source_id, valid_from, owner_seq")  # fmt: skip


def chain_facts(con: duckdb.DuckDBPyConnection, uids: Iterable[str]) -> list[dict[str, Any]] | None:
    """The chain facts of these parcels; None when the index has none built."""
    return _read(con, "chain_facts", "chain_facts_for", uids,
                 "parcel_uid, fact, subject_id, related_id")  # fmt: skip


def _holder(p: Mapping[str, Any]) -> dict[str, Any]:
    return {"ref": f"{p['source_id']}:{p['party_id']}", "raw_name": p["raw_name"],
            "valid_from": p["valid_from"], "valid_to": p["valid_to"],
            "opened_by": f"{p['source_id']}:{p['opened_by']}",
            "closed_by": f"{p['source_id']}:{p['closed_by']}" if p["closed_by"] else None,
            "deed_subtype": p["deed_subtype"], "tenancy": p["tenancy"]}  # fmt: skip


def owners_on(rows: Iterable[Mapping[str, Any]], on: date) -> list[dict[str, Any]]:
    """The holders by each source's chain on a date: periods with valid_from on or before it
    and valid_to after it (or open). A deed recorded that day is in force that day."""
    return [_holder(p) for p in rows
            if p["valid_from"] <= on and (p["valid_to"] is None or p["valid_to"] > on)]  # fmt: skip


def sole_owner_windows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Each period a deed's grantees were one name (one chain key, no unnamed grantee): who,
    from and to (open when no later deed), and the deeds that open and close it."""
    by_deed: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for p in rows:
        by_deed.setdefault((p["source_id"], p["opened_by"]), []).append(p)
    out = []
    for group in by_deed.values():
        p = group[0]
        if p["grantee_names"] == 1 and not p["unnamed_grantees"]:
            out.append({**_holder(p), "parties": sorted(f"{g['source_id']}:{g['party_id']}"
                                                         for g in group)})  # fmt: skip
    return sorted(out, key=lambda w: (w["valid_from"], w["opened_by"]))


FACT_KEYS = ("fact", "subject_id", "related_id", "value_num", "value_bool", "value_text",
             "as_of", "citations")  # fmt: skip


def summary(rows: list[dict[str, Any]] | None,
            facts: list[dict[str, Any]] | None) -> dict[str, Any]:  # fmt: skip
    """A parcel's chain for show_parcel and the title report: its periods, the holders with an
    open period (no later deed loaded), the sole-owner windows and the chain facts."""
    if rows is None:
        return {"available": False, "periods": [], "open": [], "sole_owner_windows": [],
                "facts": []}  # fmt: skip
    return {
        "available": True,
        "periods": [_holder(p) for p in rows],
        "open": [_holder(p) for p in rows if p["valid_to"] is None],
        "sole_owner_windows": sole_owner_windows(rows),
        "facts": [{k: f[k] for k in FACT_KEYS} for f in (facts or [])],
    }


# --- the lake writer ---------------------------------------------------------------------------

LAKE_TABLES = ("instrument", "instrument_party", "instrument_parcel", "party")
PROV = ("source_record_id", "source_id", "jurisdiction", "record_key", "source_uri",
        "retrieved_at", "content_sha256")  # fmt: skip


def _files(lake: Path, source_id: str, table: str) -> list[str]:
    return sorted(str(p) for p in (lake / source_id / table).glob("*.parquet"))


def _current(files: list[str]) -> str:
    """A source table's current rows (as a subquery) from its Parquet parts."""
    return (f"(SELECT * FROM read_parquet({files!r}, union_by_name = true) "  # noqa: S608
            "WHERE superseded_at IS NULL)")  # fmt: skip


def _lake_index(lake: Path, source_id: str,
                config_dir: Path | None = None) -> duckdb.DuckDBPyConnection | None:  # fmt: skip
    """An in-memory search index holding one lake source's current deeds, parties, parcel
    links and names (the tables the macros read); None when the source lacks one of them."""
    from equity.search_index import connect

    files = {t: _files(lake, source_id, t) for t in LAKE_TABLES}
    if not all(files.values()):
        return None
    con = connect(":memory:")
    con.execute(f"""INSERT INTO names (source_id, party_id, raw_name, name_key, name_flag)
        SELECT source_id, party_id, raw_name, name_key(raw_name), name_flag(raw_name)
        FROM {_current(files["party"])}""")  # noqa: S608  # fmt: skip
    con.execute(f"""INSERT INTO instruments (source_id, instrument_uid, doc_type, doc_type_raw,
            recorded_on, consideration)
        SELECT source_id, instrument_uid, doc_type, doc_type_raw, recorded_on, consideration
        FROM {_current(files["instrument"])}""")  # noqa: S608  # fmt: skip
    con.execute(f"""INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid,
            method)
        SELECT source_id, instrument_uid, parcel_uid, method
        FROM {_current(files["instrument_parcel"])}""")  # noqa: S608  # fmt: skip
    con.execute(f"""INSERT INTO instrument_parties (source_id, instrument_uid, party_id, role)
        SELECT source_id, instrument_uid, party_id, role
        FROM {_current(files["instrument_party"])}""")  # noqa: S608  # fmt: skip
    sync_subtypes(con, config_dir)
    return con


def _period_rows(con: duckdb.DuckDBPyConnection, lake: Path,
                 source_id: str) -> list[dict[str, Any]]:  # fmt: skip
    inst = _current(_files(lake, source_id, "instrument"))
    prov = ", ".join(f"i.{c} AS {c}" for c in PROV if c != "source_id")
    return _rows(con, f"""
        SELECT o.parcel_uid, o.party_id, o.owner_seq::INTEGER AS owner_seq,
               NULL::DECIMAL(7,4) AS pct_owned,
               CASE WHEN o.tenancy = 'life_estate' THEN true END AS life_estate,
               CASE WHEN o.tenancy = 'joint_survivorship' THEN true END AS survivorship,
               NULL::VARCHAR AS marital_status_raw, i.book AS deed_book,
               i.page AS deed_page, i.consideration::DECIMAL(14,2) AS sale_price,
               o.deed_subtype AS warranty_type,
               o.valid_from, o.valid_to, o.source_id, {prov}
        FROM ownership_periods_for('') o
        JOIN {inst} i ON i.source_id = o.source_id AND i.instrument_uid = o.opened_by
        ORDER BY o.parcel_uid, o.valid_from, o.owner_seq""")  # noqa: S608  # fmt: skip


def lake_rows(lake: Path, source_id: str, config_dir: Path | None = None) -> list[dict[str, Any]]:
    """ownership_period rows (V0003 columns, loader columns left out) from one lake source's
    deeds: the macros above over an in-memory index of the source's current rows, each period
    with its opening deed's provenance, book and page."""
    con = _lake_index(lake, source_id, config_dir)
    if con is None:
        return []
    try:
        return _period_rows(con, lake, source_id)
    finally:
        con.close()


def fact_run_id(source_id: str, as_of: date | None) -> str:
    """The derived_fact run_id of one source's chain facts: rule, version, the latest as_of and
    a digest of the source read (as equity.matching.derived_facts.run_id)."""
    digest = hashlib.sha256(source_id.encode()).hexdigest()[:12]
    return f"chain_of_title@{RULE_VERSION}:{as_of or 'none'}:{digest}"


def _fact_rows(con: duckdb.DuckDBPyConnection, source_id: str) -> list[dict[str, Any]]:
    """derived_fact rows (V0058) of the chain facts of the source's deeds. The lake index holds
    no parcel roll, so parcel_no_deed_loaded, which needs one, has no row here (the search
    index's chain_facts has it)."""
    rows = _rows(con, "SELECT * EXCLUDE (parcel_uid, source_id) FROM chain_facts_for('')")
    if not rows:
        return []
    run = fact_run_id(source_id, max(r["as_of"] for r in rows))
    out: list[dict[str, Any]] = []
    for r in rows:
        related = f"{r['related_kind']}:{r['related_id']}" if r["related_kind"] else ""
        key = "|".join([run, r["rule_id"], r["fact"], f"{r['subject_kind']}:{r['subject_id']}",
                        related, r["value_text"] or ""])  # fmt: skip
        out.append({**r, "row_id": hashlib.sha256(key.encode()).hexdigest()[:32],
                    "run_id": run, "citations": json.dumps(list(r["citations"]))})  # fmt: skip
    return sorted({r["row_id"]: r for r in out}.values(), key=lambda r: r["row_id"])


def lake_facts(lake: Path, source_id: str, config_dir: Path | None = None) -> list[dict[str, Any]]:
    """The chain facts of one lake source's deeds as derived_fact rows (_fact_rows)."""
    con = _lake_index(lake, source_id, config_dir)
    if con is None:
        return []
    try:
        return _fact_rows(con, source_id)
    finally:
        con.close()


def write(rows: list[dict[str, Any]], out: Path) -> int:
    """Check the rows against the schema (an in-memory migrated database, the loader adding
    row_id and fact_hash) and write one zstd Parquet file, replacing an earlier run's; no rows:
    no file. ingested_at is the latest retrieved_at of the deeds read, so a re-run on the same
    lake writes the same file."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import fixed_clock
    from equity.schema.migrate import migrate

    if not rows:
        out.unlink(missing_ok=True)
        return 0
    at: datetime = max(r["retrieved_at"] for r in rows)
    con = duckdb.connect()
    try:
        migrate(con, fixed_clock(at))
        load_bulk(con, "ownership_period", rows, fixed_clock(at))
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        order = "parcel_uid, valid_from, owner_seq"
        con.execute(f"COPY (SELECT * FROM ownership_period ORDER BY {order}) "  # noqa: S608
                    f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        tmp.replace(out)
        n = con.execute("SELECT count(*) FROM ownership_period").fetchone()
    finally:
        con.close()
    return int(n[0]) if n else 0


def deed_sources(lake: Path) -> list[str]:
    """Lake sources with instruments, parties, parcel links and party names."""
    return sorted(p.name for p in lake.iterdir() if p.is_dir()
                  and all(_files(lake, p.name, t) for t in LAKE_TABLES))  # fmt: skip


def write_facts(rows: list[dict[str, Any]], out: Path) -> int:
    """Check derived_fact rows against the schema and write one zstd Parquet file, replacing an
    earlier run's; no rows: no file."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import system_clock
    from equity.schema.migrate import migrate

    if not rows:
        out.unlink(missing_ok=True)
        return 0
    con = duckdb.connect()
    try:
        migrate(con, system_clock)
        load_bulk(con, "derived_fact", rows, system_clock)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        con.execute("COPY (SELECT * FROM derived_fact ORDER BY row_id) "  # noqa: S608
                    f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        tmp.replace(out)
        n = con.execute("SELECT count(*) FROM derived_fact").fetchone()
    finally:
        con.close()
    return int(n[0]) if n else 0


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print,
        config_dir: Path | None = None) -> dict[str, dict[str, int]]:  # fmt: skip
    """Write each source's deed chain as ownership_period rows and its chain facts as
    derived_fact rows (<source>/derived_fact/deed_chain.parquet). A source whose
    ownership_period folder holds other files (an adapter's own transfer history) is left
    alone: its periods are the source's, not this rule's."""
    written: dict[str, dict[str, int]] = {}
    for source_id in only or deed_sources(lake):
        folder = lake / source_id / "ownership_period"
        others = [p.name for p in folder.glob("*.parquet") if p.name != LAKE_FILE]
        if others:
            log(f"{source_id}: skipped, ownership_period already holds {len(others)} file(s)")
            continue
        con = _lake_index(lake, source_id, config_dir)
        if con is None:
            log(f"{source_id}: skipped, no deeds with parties and parcels")
            continue
        try:
            periods_, facts = _period_rows(con, lake, source_id), _fact_rows(con, source_id)
        finally:
            con.close()
        written[source_id] = {
            "periods": write(periods_, folder / LAKE_FILE),
            "facts": write_facts(facts, lake / source_id / "derived_fact" / LAKE_FILE),
        }
        log(f"{source_id}: {written[source_id]['periods']} ownership periods, "
            f"{written[source_id]['facts']} chain facts")  # fmt: skip
    return written


def main(argv: list[str]) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lk = sub.add_parser("lake", help="write ownership_period rows from each source's deeds")
    lk.add_argument("--lake", type=Path, default=LAKE)
    lk.add_argument("--source", action="append", help="a source_id (repeatable)")
    sub.add_parser("subtypes", help="list the deed subtypes the recorder configs give")
    args = ap.parse_args(argv)
    if args.cmd == "lake":
        run(args.lake, args.source)
        return 0
    for r in subtypes():
        print(f"{r['source_id']}\t{r['doc_type_raw']}\t{r['deed_subtype']}\t{r['label']}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
