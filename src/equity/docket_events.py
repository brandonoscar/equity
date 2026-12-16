"""Docket event classification: per-court keyword tables, exact rules, no AI.

A court config under config/courts_state/ may carry a `docket_events` table: which of its
sources' docket entries say that a judgment's clock started or stopped, that a writ of
execution or garnishment issued or came back and how, or that a motion to vacate or an appeal
was filed or decided. An entry is classified only by what its text literally says; an entry
no rule takes is a docket entry only, and nothing is ever read from the absence of an entry.

    docket_events:
      source_ids: [fl.citrus.civil]       the sources whose docket_entry rows the table reads
      <family>:                           clock, enforcement, vacate or appeal
        exclude: <regex>                  optional: an entry matching it is in no rule of the
                                          family (requests, responses, denials...)
        rules:                            first match wins, within the family
          - pattern: <regex>              searched in the upper-cased text, spaces collapsed
            exclude: <regex>              optional: a match skips this rule (the next is tried)
            event: <value>                the family's vocabulary (below)
            judgment_event: <value>       optional, enforcement only: the judgment_event an
                                          adapter writes for it (equity.schema.enums
                                          JUDGMENT_EVENTS), e.g. execution_issued

An entry can be in several families (an order vacating a judgment and dissolving a writ), at
most once in each. Vocabularies (docs/definitions.md "Docket events"):

    clock        clock_event.event (V0025): bankruptcy_stay_began, stay_lifted, appeal_filed,
                 enforcement_stayed ... An appeal decision (family appeal) is also the clock
                 event appeal_decided (clock_of).
    enforcement  ENFORCEMENT_EVENTS: writs of execution and garnishment as the docket prints
                 them, and their returns, answers and outcomes
    vacate       VACATE_EVENTS: a motion to vacate or set aside a judgment, and the order or
                 notice that grants, denies or withdraws it (judgment_detail.vacate_motion_on,
                 vacate_result)
    appeal       APPEAL_EVENTS: the appellate court's decision as the docket prints it
                 (judgment_detail.appeal_result; appeal_filed_on comes from clock appeal_filed)

Where they go: adapters that write judgments from their docket (fl.citrus.civil) write the
clock_event, judgment_event and judgment_detail rows themselves; every docket_entry of a listed
source is classified again in the search index table docket_events (store(), run by compact
and pull), which also holds the enforcement events no lake table has a vocabulary for.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR

RULE_VERSION = "1"
COURTS_DIR = "courts_state"
FAMILIES = ("clock", "enforcement", "vacate", "appeal")
ENFORCEMENT_EVENTS: tuple[str, ...] = (
    "execution_writ",
    "execution_writ_issued",
    "execution_returned",
    "execution_returned_unsatisfied",
    "execution_returned_satisfied",
    "execution_satisfied",
    "levy",
    "garnishment_writ",
    "garnishment_writ_filed",
    "garnishment_writ_issued",
    "garnishment_answer",
    "garnishment_answer_nothing_held",
    "garnishment_judgment",
    "garnishment_judgment_vacated",
    "garnishment_dismissed",
    "garnishment_satisfied",
)
VACATE_EVENTS: tuple[str, ...] = (
    "vacate_motion_filed",
    "vacate_granted",
    "vacate_denied",
    "vacate_withdrawn",
)
APPEAL_EVENTS: tuple[str, ...] = (
    "appeal_affirmed",
    "appeal_reversed",
    "appeal_modified",
    "appeal_dismissed",
)
# vacate / appeal event -> judgment_detail.vacate_result / appeal_result (V0025 vocabularies).
VACATE_RESULTS = {"vacate_granted": "granted", "vacate_denied": "denied",
                  "vacate_withdrawn": "withdrawn"}  # fmt: skip
APPEAL_RESULTS = {"appeal_affirmed": "affirmed", "appeal_reversed": "reversed",
                  "appeal_modified": "modified", "appeal_dismissed": "dismissed"}  # fmt: skip


@dataclass(frozen=True)
class Rule:
    family: str
    event: str
    pattern: re.Pattern[str]
    exclude: re.Pattern[str] | None
    judgment_event: str | None = None


@dataclass(frozen=True)
class Table:
    """One court config's docket_events table."""

    config: str
    source_ids: tuple[str, ...]
    rules: tuple[Rule, ...]
    excludes: Mapping[str, re.Pattern[str]]


@dataclass(frozen=True)
class Hit:
    family: str
    event: str
    judgment_event: str | None


def vocabulary(family: str) -> tuple[str, ...]:
    from equity.schema.enums import VOCABULARIES

    return {
        "clock": VOCABULARIES[("clock_event", "event")],
        "enforcement": ENFORCEMENT_EVENTS,
        "vacate": VACATE_EVENTS,
        "appeal": APPEAL_EVENTS,
    }[family]


def parse(spec: Mapping[str, Any], where: str) -> Table:
    """A config's docket_events mapping as a checked Table (unknown families, events,
    judgment_events or a missing source list raise ValueError)."""
    from equity.schema.enums import JUDGMENT_EVENTS

    sids = spec.get("source_ids")
    if not isinstance(sids, list) or not sids or not all(isinstance(s, str) for s in sids):
        raise ValueError(f"{where}: docket_events.source_ids must be a list of source ids")
    unknown = sorted(set(spec) - {"source_ids", *FAMILIES})
    if unknown:
        raise ValueError(f"{where}: docket_events has unknown keys {unknown}")
    rules: list[Rule] = []
    excludes: dict[str, re.Pattern[str]] = {}
    for family in FAMILIES:
        block = spec.get(family) or {}
        if block.get("exclude"):
            excludes[family] = re.compile(str(block["exclude"]))
        for r in block.get("rules") or []:
            event, jev = r.get("event"), r.get("judgment_event")
            if event not in vocabulary(family) or "pattern" not in r:
                raise ValueError(f"{where}: bad docket_events.{family} rule {dict(r)!r}")
            if jev is not None and (family != "enforcement" or jev not in JUDGMENT_EVENTS):
                raise ValueError(f"{where}: bad judgment_event in {dict(r)!r}")
            ex = r.get("exclude")
            rules.append(Rule(family, str(event), re.compile(str(r["pattern"])),
                              re.compile(str(ex)) if ex else None,
                              None if jev is None else str(jev)))  # fmt: skip
    return Table(where, tuple(sids), tuple(rules), excludes)


@cache
def _tables(config_dir: Path) -> tuple[Table, ...]:
    out = []
    for path in sorted((config_dir / COURTS_DIR).glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(data, dict) and data.get("docket_events"):
            out.append(parse(data["docket_events"], f"{COURTS_DIR}/{path.name}"))
    return tuple(out)


def tables(config_dir: Path | None = None) -> dict[str, Table]:
    """source_id -> its docket_events table, from every court config that has one (a source
    named by two configs raises ValueError)."""
    out: dict[str, Table] = {}
    for t in _tables(config_dir or CONFIG_DIR):
        for sid in t.source_ids:
            if sid in out:
                raise ValueError(f"{sid}: docket_events in {out[sid].config} and {t.config}")
            out[sid] = t
    return out


def table_for(source_id: str, config_dir: Path | None = None) -> Table | None:
    return tables(config_dir).get(source_id)


def normalize(text: str) -> str:
    return " ".join(text.upper().split())


def classify(table: Table | None, text: str) -> tuple[Hit, ...]:
    """The first matching rule of each family, in FAMILIES order; () when none takes it."""
    if table is None:
        return ()
    t = normalize(text)
    hits: list[Hit] = []
    for family in FAMILIES:
        ex = table.excludes.get(family)
        if ex is not None and ex.search(t):
            continue
        for rule in table.rules:
            if rule.family != family or not rule.pattern.search(t):
                continue
            if rule.exclude is not None and rule.exclude.search(t):
                continue
            hits.append(Hit(family, rule.event, rule.judgment_event))
            break
    return tuple(hits)


def event_of(table: Table | None, text: str, family: str) -> Hit | None:
    return next((h for h in classify(table, text) if h.family == family), None)


def clock_of(table: Table | None, text: str) -> str | None:
    """The clock_event an entry records: its clock rule, else appeal_decided when an appeal
    rule takes it (the docket prints the appellate decision)."""
    hits = {h.family: h.event for h in classify(table, text)}
    if "clock" in hits:
        return hits["clock"]
    return "appeal_decided" if "appeal" in hits else None


def detail_fields(
    table: Table | None, entries: Iterable[tuple[date, str]], entered_on: date
) -> dict[str, Any]:
    """judgment_detail's vacate and appeal columns from the docket entries tied to one judgment,
    dated on or after its entry: vacate_motion_on (the first motion to vacate), vacate_result
    (the latest grant, denial or withdrawal), appeal_filed_on (the first clock appeal_filed)
    and appeal_result (the latest decision). A column no entry states stays None: no entry
    is never read as 'pending' or 'none'."""
    out: dict[str, Any] = {"vacate_motion_on": None, "vacate_result": None,
                           "appeal_filed_on": None, "appeal_result": None}  # fmt: skip
    for on, text in sorted(entries):
        if on < entered_on:
            continue
        for h in classify(table, text):
            if h.family == "vacate" and h.event == "vacate_motion_filed":
                out["vacate_motion_on"] = out["vacate_motion_on"] or on
            elif h.family == "vacate":
                out["vacate_result"] = VACATE_RESULTS[h.event]
            elif h.family == "appeal":
                out["appeal_result"] = APPEAL_RESULTS[h.event]
            elif h.family == "clock" and h.event == "appeal_filed":
                out["appeal_filed_on"] = out["appeal_filed_on"] or on
    return out


# -- the search index table -----------------------------------------------------------------
INDEX_COLUMNS = (
    "source_id VARCHAR, case_uid VARCHAR, entry_no INTEGER, entry_date DATE, family VARCHAR, "
    "event VARCHAR, judgment_event VARCHAR, judgments_before INTEGER, config VARCHAR, "
    "rule_version VARCHAR, text VARCHAR"
)


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = ?", [table]
    ).fetchone()
    return bool(row and row[0])


def store(
    con: duckdb.DuckDBPyConnection,
    log: Any = lambda _m: None,
    config_dir: Path | None = None,
) -> int:
    """(Re)build the search index table docket_events from docket_entries: one row per entry
    and family a rule of its source's table takes, with judgments_before (the case's
    judgments in the index entered on or before the entry; NULL when the index has no
    judgments table). Built aside and swapped in. Returns its row count."""
    by_source = tables(config_dir)
    con.execute(f"CREATE OR REPLACE TABLE _de_new ({INDEX_COLUMNS})")
    sids = sorted(by_source)
    if _has(con, "docket_entries") and sids:
        marks = ", ".join("?" for _ in sids)
        texts = con.execute(
            f"SELECT DISTINCT source_id, text FROM docket_entries WHERE source_id IN ({marks}) "  # noqa: S608
            "AND text IS NOT NULL",
            sids,
        ).fetchall()
        rows = [(sid, text, h.family, h.event, h.judgment_event, by_source[sid].config)
                for sid, text in texts for h in classify(by_source[sid], text)]  # fmt: skip
        con.execute(
            "CREATE OR REPLACE TEMP TABLE _de_class (source_id VARCHAR, text VARCHAR, "
            "family VARCHAR, event VARCHAR, judgment_event VARCHAR, config VARCHAR)"
        )
        if rows:
            con.executemany("INSERT INTO _de_class VALUES (?, ?, ?, ?, ?, ?)", rows)
        before = (
            "(SELECT count(*) FROM judgments j WHERE j.source_id = d.source_id "
            "AND j.case_uid = d.case_uid AND j.entered_on <= d.entry_date)"
            if _has(con, "judgments")
            else "NULL"
        )
        con.execute(f"""
            INSERT INTO _de_new
            SELECT DISTINCT d.source_id, d.case_uid, d.entry_no, d.entry_date, c.family,
                   c.event, c.judgment_event, {before}, c.config, '{RULE_VERSION}', d.text
            FROM docket_entries d JOIN _de_class c USING (source_id, text)""")  # noqa: S608
        con.execute("DROP TABLE _de_class")
    con.execute("CREATE OR REPLACE TABLE docket_events AS SELECT * FROM _de_new "
                "ORDER BY case_uid, entry_date, family, event")  # fmt: skip
    con.execute("DROP TABLE _de_new")
    row = con.execute("SELECT count(*) FROM docket_events").fetchone()
    n = int(row[0]) if row else 0
    log(f"docket_events {n:,}")
    return n


def events_for(
    con: duckdb.DuckDBPyConnection, case_uids: Iterable[str]
) -> list[dict[str, Any]] | None:
    """The stored docket events of these cases, ordered; None when the index has no
    docket_events table (built before it)."""
    if not _has(con, "docket_events"):
        return None
    uids = sorted({u for u in case_uids if u})
    if not uids:
        return []
    marks = ", ".join("?" for _ in uids)
    cur = con.execute(
        f"SELECT source_id, case_uid, entry_no, entry_date, family, event, judgment_event, "  # noqa: S608
        f"judgments_before, text FROM docket_events WHERE case_uid IN ({marks}) "
        "ORDER BY case_uid, entry_date, family, event",
        uids,
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
