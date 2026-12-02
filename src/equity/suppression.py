"""Suppression lists and source-use tags, applied at every export. Exact rules, no AI.

Suppression lists are private (config/private/suppression/, git-ignored, never committed):

  protected_person.csv   people whose name and address the law shields (New Jersey's Daniel's
                         Law and the judge and official address laws in WI, RI, TX, MD, IL)
  do_not_contact.csv     people who asked not to be contacted
  deletion_request.csv   people who asked for their records to be deleted

Each file has a header and a `name` column (other columns are kept for the record only:
zip5, added_on, reason). A row of an export is suppressed when any of its person-name columns
(NAME_COLUMNS) has the same name key as a listed name, under either key: the name's words in
upper case, punctuation dropped, sorted (so "SMITH, JOHN" = "JOHN SMITH"), or the same with
one-letter words dropped ("JOHN A SMITH" = "JOHN SMITH"). The match is on the name alone, so
a list suppresses everyone of that name: over-suppression is the safe side. With no
suppression folder, exports are written unfiltered and reported as not checked (the action
gate then blocks every row: suppression_not_checked).

Source-use tags: each source's `use_restrictions` from its config (top level or under
`terms`), plus `voter_derived` for every voter file (*.voter_file). ACTION_TAGS are the tags
that bar acting on a record (collection, mailing, commercial name lists, voter or motor
vehicle data); the gate carries every row's tags and blocks on these (use_restricted).

    export_csv(con, "SELECT ... FROM t", out_path)   # writes the CSV, returns counts
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import duckdb
import yaml

from equity.config import CONFIG_DIR

SUPPRESSION_DIR = CONFIG_DIR / "private" / "suppression"
LISTS = ("protected_person", "do_not_contact", "deletion_request")
NAME_COLUMNS = ("debtor_name", "owner_name", "example_debtor_name", "person_name", "subject")
ACTION_TAGS = frozenset({
    "not_for_collection_or_enforcement", "planning_research_only", "no_mailing_list",
    "no_commercial_name_address_lists", "agency_use_stated", "voter_derived", "dppa",
})  # fmt: skip

KEY_SQL = r"""
CREATE OR REPLACE MACRO sup_words(x) AS
    list_sort(list_filter(string_split(regexp_replace(upper(coalesce(x, '')), '[^A-Z ]', ' ',
                                                      'g'), ' '), lambda w: w <> ''));
CREATE OR REPLACE MACRO sup_key(x) AS array_to_string(sup_words(x), ' ');
CREATE OR REPLACE MACRO sup_key_short(x) AS
    array_to_string(list_filter(sup_words(x), lambda w: length(w) > 1), ' ');
"""


@dataclass(frozen=True)
class Suppression:
    """Listed names by list (raw strings as written)."""

    names: dict[str, tuple[str, ...]]

    @property
    def total(self) -> int:
        return sum(len(v) for v in self.names.values())


def load(folder: Path | None = None) -> Suppression | None:
    """The suppression lists (default SUPPRESSION_DIR), or None when the folder does not
    exist (not checked)."""
    folder = folder if folder is not None else SUPPRESSION_DIR
    if not folder.is_dir():
        return None
    names: dict[str, tuple[str, ...]] = {}
    for kind in LISTS:
        path = folder / f"{kind}.csv"
        if not path.exists():
            names[kind] = ()
            continue
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if "name" not in (reader.fieldnames or []):
                raise ValueError(f"{path.name}: needs a 'name' column")
            names[kind] = tuple(r["name"].strip() for r in reader if (r["name"] or "").strip())
    return Suppression(names)


def name_keys(name: str | None) -> frozenset[str]:
    """The two keys of a name (as KEY_SQL computes them), without empty ones."""
    words = sorted(w for w in re.sub(r"[^A-Z ]", " ", (name or "").upper()).split(" ") if w)
    keys = {" ".join(words), " ".join(w for w in words if len(w) > 1)}
    return frozenset(k for k in keys if k)


def listed_keys(sup: Suppression) -> frozenset[str]:
    return frozenset(k for names in sup.names.values() for n in names for k in name_keys(n))


def export_csv(
    con: duckdb.DuckDBPyConnection, select_sql: str, out: Path,
    lists: bool | Suppression | None = True, purpose: str = "internal_review",
) -> dict[str, object]:  # fmt: skip
    """Write select_sql's rows to a CSV with header, without suppressed rows.

    lists: True loads SUPPRESSION_DIR; None or False writes unfiltered (not checked).
    Every export is recorded in the action log (equity.security.log_action, counts only)."""
    sup = load() if lists is True else (lists or None)
    con.execute(f"CREATE OR REPLACE TEMP TABLE sup_export AS {select_sql}")
    suppressed = 0
    if sup is not None:
        con.execute(KEY_SQL)
        con.execute("CREATE OR REPLACE TEMP TABLE sup_keys (k VARCHAR)")
        keys = sorted(listed_keys(sup))
        if keys:
            con.executemany("INSERT INTO sup_keys VALUES (?)", [[k] for k in keys])
        cols = {r[0] for r in con.execute("DESCRIBE sup_export").fetchall()}
        named = [c for c in NAME_COLUMNS if c in cols]
        if named:
            # column names come from NAME_COLUMNS only
            hit = " OR ".join(f"sup_key({c}) IN (SELECT k FROM sup_keys) OR "  # noqa: S608
                              f"sup_key_short({c}) IN (SELECT k FROM sup_keys)"
                              for c in named)  # fmt: skip
            row = con.execute(f"SELECT count(*) FROM sup_export WHERE {hit}").fetchone()  # noqa: S608
            suppressed = int(row[0]) if row else 0
            con.execute(f"DELETE FROM sup_export WHERE {hit}")  # noqa: S608
    out.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY sup_export TO '{out.as_posix()}' (HEADER)")
    row = con.execute("SELECT count(*) FROM sup_export").fetchone()
    from equity.security import log_action

    log_action("csv_export", out, int(row[0]) if row else 0, suppressed, sup is not None,
               purpose)  # fmt: skip
    return {"suppression_checked": sup is not None, "suppressed": suppressed}


def _config_tags(data: object) -> tuple[str | None, set[str]]:
    if not isinstance(data, dict):
        return None, set()
    terms = data.get("terms") if isinstance(data.get("terms"), dict) else {}
    raw = data.get("use_restrictions") or (terms or {}).get("use_restrictions") or ()
    sid = data.get("source_id")
    return (str(sid) if sid else None), {str(t) for t in raw}


def source_tags(
    config_dir: Path = CONFIG_DIR, source_ids: Iterable[str] = ()
) -> dict[str, frozenset[str]]:
    """source_id -> its use tags, from every config file, plus voter_derived on voter files
    (source_ids: registered ids to tag that have no config, e.g. code-defined adapters)."""
    out: dict[str, set[str]] = {}
    for path in sorted(config_dir.rglob("*.yaml")):
        if "private" in path.relative_to(config_dir).parts:
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        sid, tags = _config_tags(data)
        if sid and tags:
            out.setdefault(sid, set()).update(tags)
    # Adapters whose config is in code, not a file.
    from equity.adapters.indiana_sdf import CONFIG as IN_SDF

    for data in (IN_SDF.data,):
        sid, tags = _config_tags(dict(data))
        if sid and tags:
            out.setdefault(sid, set()).update(tags)
    for sid in source_ids:
        if sid.endswith(".voter_file"):
            out.setdefault(sid, set()).add("voter_derived")
    return {k: frozenset(v) for k, v in out.items()}


def tags_for(source_id: str, tags: Mapping[str, frozenset[str]]) -> frozenset[str]:
    """A source's use tags; any voter file is voter_derived, registered or delivered."""
    found = set(tags.get(source_id, frozenset()))
    if source_id.endswith(".voter_file"):
        found.add("voter_derived")
    return frozenset(found)
