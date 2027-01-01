"""Recorded mortgages tied to parcels by the borrower and the town, for a clerk whose index prints
a town, or nothing at all, about where the land is: instrument_parcel rows labeled 'linked by rule'.
Exact comparisons, no AI. Nothing is written for a clerk until the owner approves the rule for it.

    uv run python -m equity.deed_links run --source ny.westchester.clerk_index    # deeds first
    uv run python -m equity.town_loans report                                     # counts only

equity.mortgage_links ties a loan to the deed recorded the same day. A refinance has no deed that
day. This rule ties it to the one parcel its borrower owns in the town the loan prints.

Rule town_loan.same_owner_town, version 1 (config/town_loans.yaml):
  * A loan is a current MORTGAGE or DEED_OF_TRUST of a listed clerk that has no parcel of its own
    and prints exactly one town, one that the settings name.
  * Its borrowers are the names printed as borrower that are not also its lender and not a public
    agency (settings, `agencies`: an industrial development agency signs many companies' loans).
  * Names are the same when they hold the same words in any order, as the matcher compares them:
    people two words or more, each person of a joint name apart; companies without the legal form,
    unless both print one and the two differ (LLC, INC).
  * Names are alike, which can stop a link and never makes one, when all the words of two letters
    or more of one (two words or more) stand in the other: a middle name or JR more, another
    initial. Apostrophes are dropped and a particle may be written with the next word (O X, DE LA
    X). Companies are alike by the same words or the same letters in a row, legal form, THE, OF
    and AND left out and STREET, ASSOCIATES and the like shortened.
  * A parcel fits when it is in that town and
      deed  a deed to a borrower, recorded on or before the loan, is tied to it, or
      list  the owner list names a borrower on it, unless the parcel's own tied deed was recorded
            after the loan and is not from a borrower (bought later). Where that deed is on or
            before the loan and from a borrower, or a name like theirs, to somebody else, the two
            disagree: the parcel is counted and takes no loan.
  * The loan takes the parcel only when it is the only one that fits, over all its borrowers and
    all names like theirs.
  * No link ("can't tell") while one of these is open. A deed counts here when it prints the
    loan's town or no known town, and by names that are alike:
      - a deed to a borrower on or before the loan is tied to no parcel in that town: the loan may
        be on that land, sold since or not;
      - the same for such a deed after the loan, when only the owner list names the borrower on
        the parcel: it may have been bought then;
      - a deed to a borrower within 30 days after the loan: the loan may have paid for that land;
      - a borrower deeded land there to somebody else on or after the day of the loan, or, tied to
        no parcel there, after the day the owner list runs to: the loan may have been on what was
        sold, or the list is old;
      - the same between the deed to them and the loan, tied to no parcel, when the owner list does
        not name them: what they sold may be this parcel;
      - a deed recorded the same day, not from a borrower and not tied to this parcel, that may be
        the loan's own purchase with the buyer spelled in another way: a buyer's name is a
        borrower's but for one letter of one word, initials aside, or the deed is numbered just
        before the loan and a buyer's whole name is within three letters of a borrower's;
      - only the owner list names the borrower, and the deed it prints for the parcel is tied to
        none and in a book of the clerk's that begins after the loan: it may have been bought then.

The day the owner list runs to is the end of the last month whose deeds still have their buyer on
it nearly as often as usual (LIST_SHARE of the middle month): a list published later goes on
naming the sellers.

A clerk who prints no town (`towns: whole county`, Erie NY): the county stands for the town in all
of the above. The loan takes the one parcel its borrower owns in the county. A clerk who prints
more than one text there is refused.

A name on both sides of a deed neither buys nor sells. A trust's founder and an estate's deceased
count as the person, as in the matcher.

What it cannot see: land a borrower owned before the index begins and sold before the owner list;
two people of the same name in one town (or county). `equity.town_loans check` measures the rule in
three ways:
  hidden deed      loans whose parcel the deed recorded with them gives (equity.mortgage_links):
                   those deeds are hidden and the rule must land on the same parcel without them.
                   Where a name still leads there it can only be right, so this mostly measures
                   the owner list
  land not found   the same loans, only those whose borrower no name leads to on that parcel: the
                   rule should say nothing, and each link it makes is to other land
  second borrower  the rule runs on one borrower of a loan; another of its borrowers must be
                   named on that parcel by the owner list or a deed to it

evidence always holds `label` ('linked by rule'), the rule, the loan's reference, the town,
whether a deed, the owner list or both name the borrower, the deed to them when there is one, and
the day the owner list runs to: the parcel is worked out, not printed on the record, and must be
shown that way. When only the list names them, this index does not say when they bought. No link
says nothing about a loan.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from itertools import combinations
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR, _load
from equity.court_land import _files
from equity.deed_links import LAKE, PROVENANCE, _absent, _current, write_rows
from equity.mortgage_links import LABEL, MORTGAGES

CONFIG = "town_loans.yaml"
FILE = "town_loans.parquet"
RULE = "town_loan.same_owner_town@1"
METHOD = "same_owner_town"
COUNTY = "whole county"  # settings: the clerk prints no town
SOON_DAYS = 30
LIST_SHARE = 0.9
SHORT = {"STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN",
         "PLACE": "PL", "BOULEVARD": "BLVD", "COURT": "CT", "TERRACE": "TER", "PARKWAY": "PKWY",
         "HIGHWAY": "HWY", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W",
         "ASSOCIATES": "ASSOC", "ASSOCIATION": "ASSOC", "ASSN": "ASSOC", "DEVELOPMENT": "DEV",
         "DEVELOPERS": "DEV", "PROPERTIES": "PROP", "PROPERTY": "PROP", "PROPS": "PROP",
         "MANAGEMENT": "MGMT", "HOLDINGS": "HOLDING", "ENTERPRISES": "ENTERPRISE",
         "INVESTMENTS": "INVESTMENT", "PARTNERS": "PARTNER", "BROTHERS": "BROS",
         "THE": "", "OF": "", "AND": ""}  # fmt: skip
PARTICLES = frozenset(["O", "D", "MC", "MAC", "DE", "DEL", "DELLA", "DI", "DA", "LA", "LE", "LO",
                       "ST", "SAN", "SANTA", "VAN", "VON", "DER", "DEN", "DOS", "DES",
                       "DU"])  # fmt: skip
RESULTS = ("tied", "has a parcel already", "no single known town", "no usable borrower name",
           "borrower is no known owner there", "two or more parcels fit",
           "a deed to the borrower has no known parcel",
           "borrower bought land there within 30 days",
           "borrower deeded land there away",
           "a deed that day names a buyer much like the borrower",
           "the owner list's deed is newer than the loan")  # fmt: skip


@dataclass(frozen=True)
class TownSpec:
    parcels: str
    county: str
    towns: Mapping[str, str]  # the town as the index prints it -> how its parcel ids begin;
    #                           empty: the index prints none, and the whole county is one place
    agencies: tuple[str, ...] = ()  # patterns of names that never stand for the borrower
    approved: date | None = None  # the day the owner approved the rule for this clerk


def parse(data: Mapping[str, Any]) -> dict[str, TownSpec]:
    clerks = data.get("clerks")
    if not isinstance(clerks, dict) or not clerks or set(data) != {"clerks"}:
        raise ValueError(f"{CONFIG}: clerks must be a non-empty mapping, and nothing beside it")
    out = {}
    for source_id, d in clerks.items():
        where = f"{CONFIG}: {source_id}"
        if not isinstance(d, dict) or set(d) != {"approved", "parcels", "county", "towns",
                                                 "agencies"}:  # fmt: skip
            raise ValueError(f"{where}: must have approved, parcels, county, towns and agencies, "
                             "and nothing else")  # fmt: skip
        if d["approved"] is not None and type(d["approved"]) is not date:
            raise ValueError(f"{where}: approved must be a day (2027-01-04) or null")
        if d["approved"] and d["approved"] > datetime.now(UTC).date():
            raise ValueError(f"{where}: approved is a day still to come")
        if not isinstance(d["parcels"], str) or not re.fullmatch(r"\d{5}", str(d["county"])):
            raise ValueError(f"{where}: parcels is a source_id, county five digits")
        towns = d["towns"]
        if towns == COUNTY:
            towns = {}
        elif not isinstance(towns, dict) or not towns or not all(
                isinstance(v, str) and v for v in towns.values()):  # fmt: skip
            raise ValueError(f"{where}: towns must give each town the start of its parcel ids, or "
                             f"be '{COUNTY}'")  # fmt: skip
        elif len({len(v) for v in towns.values()}) != 1 or len(set(towns.values())) != len(towns):
            raise ValueError(f"{where}: the starts must be of one length, each for one town")
        if not isinstance(d["agencies"], list) or not all(
                isinstance(a, str) and a for a in d["agencies"]):  # fmt: skip
            raise ValueError(f"{where}: agencies must be a list of patterns")
        for a in d["agencies"]:
            re.compile(a)
        out[str(source_id)] = TownSpec(d["parcels"], str(d["county"]), dict(towns),
                                       tuple(d["agencies"]), d["approved"])  # fmt: skip
    return out


def _said_once(node: yaml.Node | None) -> None:
    """Refuses a key given twice in one mapping: YAML would keep the last and drop the first."""
    if isinstance(node, yaml.MappingNode):
        keys = [k.value for k, _ in node.value]
        if twice := sorted({k for k in keys if keys.count(k) > 1}):
            raise ValueError(f"{CONFIG}: {twice[0]} is given twice")
        for _, value in node.value:
            _said_once(value)


@cache
def load(config_dir: Path | None = None) -> dict[str, TownSpec]:
    text = ((config_dir or CONFIG_DIR) / CONFIG).read_text(encoding="utf-8")
    _said_once(yaml.compose(text, Loader=yaml.SafeLoader))
    return parse(_load(CONFIG, config_dir))


def loose(name: str, company: bool) -> tuple[set[str], set[str]]:
    """(whole, part) keys of a name. Two names are alike when a whole key of one is a whole or a
    part key of the other (module docstring)."""
    words = re.findall(r"[A-Z0-9]+", re.sub(r"['\u2019.]", "", name.upper()))
    if company:
        words = [w for w in (SHORT.get(w, w) for w in words) if w]
        return {" ".join(sorted(set(words))), "".join(words)} - {""}, set()
    joined, stem = [], ""
    for i, w in enumerate(words):
        stem += w
        if w not in PARTICLES or i == len(words) - 1:
            joined.append(stem)
            stem = ""
    whole: set[str] = set()
    part: set[str] = set()
    for reading in (words, joined):
        long = sorted({w for w in reading if len(w) > 1})
        if len(long) < 2:
            long = sorted(set(reading))
        whole.add(" ".join(long))
        part |= {" ".join(c) for n in (2, 3) if n < len(long) for c in combinations(long, n)}
    return whole, part


def _name_keys(con: duckdb.DuckDBPyConnection, names_sql: str) -> None:
    """tl_key (raw_name, k): every person or company a printed name holds. A company that prints no
    legal form gets a key for each form, so that it equals any of them. tl_loose (k, key, whole):
    the keys by which two names are alike."""
    from equity.matching.names import owner_name_variants
    from equity.matching.orgs import _FORMS, classify

    every_form = sorted({form for _, form in _FORMS})
    names = [r[0] for r in con.execute(names_sql).fetchall() if r[0]]
    with tempfile.TemporaryDirectory() as tmp:
        path, path_loose = Path(tmp) / "names.csv", Path(tmp) / "loose.csv"
        said: set[tuple[str, bool]] = set()
        with path.open("w", newline="", encoding="utf-8") as f:
            out = csv.writer(f)
            out.writerow(["raw_name", "name", "form"])
            for raw in names:
                c = classify(raw)
                if c.party_kind == "org" and c.org_name_norm:
                    forms = [c.org_form] if c.org_form else ["NONE", *every_form]
                    out.writerows([raw, c.org_name_norm, form] for form in forms)
                    said.add((c.org_name_norm, True))
                    continue
                people = {raw, *(v for v, _ in owner_name_variants(raw))}
                out.writerows([raw, v, "-"] for v in people)
                said |= {(v, False) for v in people}
        with path_loose.open("w", newline="", encoding="utf-8") as f:
            out = csv.writer(f)
            out.writerow(["name", "company", "key", "whole"])
            for name, company in said:
                whole, part = loose(name, company)
                out.writerows([name, company, key, True] for key in whole)
                out.writerows([name, company, key, False] for key in part - whole)
        con.execute("""CREATE TEMP TABLE tl_key AS
            WITH words AS (
                SELECT raw_name, name, form, list_sort(list_distinct(list_filter(string_split(
                    regexp_replace(upper(replace(name, '.', '')), '[^A-Z0-9]+', ' ', 'g'), ' '),
                    lambda x: x <> ''))) AS w
                FROM read_csv(?, header=true, delim=',', quote='"', escape='"',
                              columns={'raw_name': 'VARCHAR', 'name': 'VARCHAR',
                                       'form': 'VARCHAR'}))
            SELECT DISTINCT raw_name, name, form <> '-' AS company,
                   CASE WHEN form = '-' THEN array_to_string(w, ' ')
                        ELSE 'org:' || form || ':' || array_to_string(w, ' ') END AS k
            FROM words WHERE len(w) >= CASE WHEN form = '-' THEN 2 ELSE 1 END""",
            [str(path)])  # fmt: skip
        con.execute("""CREATE TEMP TABLE tl_loose AS
            SELECT DISTINCT y.k, l.key, l.whole FROM tl_key y JOIN read_csv(?, header=true,
                delim=',', quote='"', escape='"', columns={'name': 'VARCHAR',
                    'company': 'BOOLEAN', 'key': 'VARCHAR', 'whole': 'BOOLEAN'}) l
              ON l.name = y.name AND l.company = y.company""", [str(path_loose)])  # fmt: skip


def _town(column: str, spec: TownSpec) -> str:
    """The town digits of a parcel id; one text for all of them where the county is one place."""
    if not spec.towns:
        return f"'{COUNTY}'"
    return f"left(split_part({column}, '-', 2), {len(next(iter(spec.towns.values())))})"


def prepare(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str, spec: TownSpec) -> None:
    """The clerk's loans and deeds, their names and towns, and the owner list, as tl_* tables.
    Raises when a finished part is not here, or no deed is tied to a parcel: a missing deed would
    make two parcels look like one."""
    for src, tables in ((source_id, ("instrument", "instrument_party", "party",
                                     "instrument_parcel")),
                        (spec.parcels, ("owner_snapshot", "party"))):  # fmt: skip
        for table in tables:
            if absent := _absent(lake / src, table):
                raise RuntimeError(f"{src}: the {table} rows of {len(absent)} finished parts are "
                                   f"not in {lake} ({absent[0]} first); pull them")  # fmt: skip
            if table != "instrument_parcel" and not _files(lake, table, [src]):
                raise RuntimeError(f"{src}: no {table} parts in {lake}")

    def t(src: str, table: str) -> str:
        return _current(con, _files(lake, table, [src]))

    kinds = ", ".join(f"'{k}'" for k in ("DEED", *MORTGAGES))
    con.execute(f"""CREATE TEMP TABLE tl_docs AS
        SELECT instrument_uid AS uid, doc_type, recorded_on, instrument_number, book, page,
               legal_desc_raw, {", ".join(PROVENANCE)}
        FROM {t(source_id, "instrument")}
        WHERE doc_type IN ({kinds}) AND jurisdiction = ? AND recorded_on IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY instrument_uid ORDER BY retrieved_at DESC) = 1
        """, [spec.county])  # noqa: S608  # fmt: skip
    con.execute("CREATE TEMP TABLE tl_towns (name VARCHAR, town VARCHAR)")
    if spec.towns:
        con.executemany("INSERT INTO tl_towns VALUES (?, ?)", list(spec.towns.items()))
    else:
        said = con.execute("""SELECT DISTINCT trim(legal_desc_raw) FROM tl_docs
            WHERE trim(legal_desc_raw) <> '' ORDER BY 1 LIMIT 2""").fetchall()
        if len(said) > 1:  # it does print something about where the land is
            raise RuntimeError(f"{source_id}: not a clerk for '{COUNTY}': it prints more than one "
                               f"text for the land ({said[0][0]!r}, {said[1][0]!r})")  # fmt: skip
        con.execute("INSERT INTO tl_towns VALUES ($1, $1)", [COUNTY])
        con.execute("UPDATE tl_docs SET legal_desc_raw = ?", [COUNTY])
    con.execute("""CREATE TEMP TABLE tl_town AS
        SELECT d.uid, t.town, count(*) OVER (PARTITION BY d.uid) AS printed
        FROM (SELECT uid, trim(unnest(string_split(legal_desc_raw, ','))) AS name FROM tl_docs) d
        LEFT JOIN tl_towns t USING (name)""")
    lots = [f for f in _files(lake, "instrument_parcel", [source_id]) if Path(f).name != FILE]
    con.execute("CREATE TEMP TABLE tl_lots (uid VARCHAR, parcel_uid VARCHAR, deed VARCHAR)")
    if lots:
        con.execute(f"""INSERT INTO tl_lots SELECT DISTINCT instrument_uid, parcel_uid,
                CASE WHEN method = 'same_day_deed'
                     THEN json_extract_string(evidence, '$.deed.instrument_uid') END
            FROM {_current(con, lots)}""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE tl_printed AS
        SELECT DISTINCT ip.instrument_uid AS uid, ip.role, p.raw_name
        FROM {t(source_id, "instrument_party")} ip JOIN {t(source_id, "party")} p USING (party_id)
        WHERE ip.instrument_uid IN (SELECT uid FROM tl_docs)
          AND ip.role IN ('grantor', 'grantee', 'borrower', 'lender')""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE tl_list AS
        SELECT DISTINCT o.parcel_uid, p.raw_name, {_town("o.parcel_uid", spec)} AS town,
               nullif(ltrim(trim(o.deed_book), '0'), '') AS deed_book
        FROM {t(spec.parcels, "owner_snapshot")} o
        JOIN {t(spec.parcels, "party")} p USING (party_id)
        WHERE left(o.parcel_uid, 5) = ?""", [spec.county])  # noqa: S608  # fmt: skip
    _name_keys(con, "SELECT raw_name FROM tl_printed UNION SELECT raw_name FROM tl_list")
    con.execute("""CREATE TEMP TABLE tl_names AS
        SELECT DISTINCT uid, role, k FROM tl_printed JOIN tl_key USING (raw_name)""")
    con.execute("""CREATE TEMP TABLE tl_owner AS
        SELECT DISTINCT parcel_uid, town, k FROM tl_list JOIN tl_key USING (raw_name)
        """)
    con.execute(f"""CREATE TEMP TABLE tl_place AS
        SELECT d.uid, d.recorded_on, l.parcel_uid, {_town("l.parcel_uid", spec)} AS town
        FROM tl_docs d JOIN tl_lots l USING (uid) WHERE d.doc_type = 'DEED'
          AND left(l.parcel_uid, 5) = ?""", [spec.county])  # noqa: S608  # fmt: skip
    # the day the owner list runs to (module docstring); a month of very few deeds says nothing
    last = con.execute(
        """WITH deeds AS (
            SELECT p.uid, p.recorded_on, EXISTS (SELECT 1 FROM tl_names n JOIN tl_owner o USING (k)
                WHERE n.uid = p.uid AND n.role = 'grantee'
                  AND o.parcel_uid = p.parcel_uid) AS listed FROM tl_place p),
        months AS (SELECT last_day(recorded_on) AS day, count(*) AS n, avg(listed::INT) AS share
                   FROM deeds GROUP BY 1),
        full_months AS (SELECT * FROM months WHERE n >= 0.1 * (SELECT median(n) FROM months))
        SELECT max(day) FROM full_months
        WHERE share >= ? * (SELECT median(share) FROM full_months)""",
        [LIST_SHARE],
    ).fetchone()
    if last is None or last[0] is None:
        raise RuntimeError(f"{source_id}: no deed is tied to a parcel; run equity.deed_links "
                           "first")  # fmt: skip
    con.execute("CREATE TEMP TABLE tl_last AS SELECT ?::DATE AS day", [last[0]])
    # parcels whose printed deed is tied to none, and the first day of its book, where the clerk's
    # papers print books
    con.execute("""CREATE TEMP TABLE tl_newer AS
        WITH books AS (SELECT ltrim(trim(book), '0') AS book, min(recorded_on) AS day
                       FROM tl_docs WHERE doc_type = 'DEED' GROUP BY 1)
        SELECT l.parcel_uid, min(f.day) AS day FROM tl_list l JOIN books f ON f.book = l.deed_book
        WHERE NOT EXISTS (SELECT 1 FROM tl_place p WHERE p.parcel_uid = l.parcel_uid
                          AND p.recorded_on >= f.day) GROUP BY 1""")
    # a deed once for each name: is it on the receiving side, the giving side, or both
    con.execute("""CREATE TEMP TABLE tl_deed AS
        SELECT d.uid, d.recorded_on, n.k, bool_or(n.role = 'grantee') AS takes,
               bool_or(n.role = 'grantor') AS gives
        FROM tl_docs d JOIN tl_names n USING (uid)
        WHERE d.doc_type = 'DEED' AND n.role IN ('grantor', 'grantee') GROUP BY ALL""")
    con.execute("""CREATE TEMP TABLE tl_loan AS
        SELECT d.uid, d.recorded_on, t.town FROM tl_docs d
        LEFT JOIN (SELECT uid, town FROM tl_town WHERE printed = 1) t USING (uid)
        WHERE d.doc_type <> 'DEED'""")
    agency = "|".join(f"(?:{a})" for a in spec.agencies) or "a^"
    con.execute("""CREATE TEMP TABLE tl_borrower AS
        SELECT DISTINCT p.uid, y.k FROM tl_printed p JOIN tl_loan USING (uid)
        JOIN tl_key y USING (raw_name)
        WHERE p.role = 'borrower' AND NOT regexp_matches(upper(p.raw_name), ?)
          AND NOT EXISTS (SELECT 1 FROM tl_names x JOIN tl_loose a ON a.k = x.k AND a.whole
                          JOIN tl_loose b ON b.key = a.key AND b.whole
                          WHERE x.uid = p.uid AND x.role = 'lender' AND b.k = y.k)""",
                [agency])  # fmt: skip
    # the words of a name, for a buyer spelled in another way
    con.execute("""CREATE TEMP TABLE tl_words AS
        SELECT k, string_split(regexp_replace(k, '^org:[^:]*:', ''), ' ') AS w
        FROM (SELECT k FROM tl_borrower UNION SELECT k FROM tl_deed WHERE takes)""")
    # names of deeds and of the list that are alike a borrower's; near: the same but for initials
    con.execute("""CREATE TEMP TABLE tl_like AS
        WITH b AS (SELECT * FROM tl_loose WHERE k IN (SELECT k FROM tl_borrower)),
        o AS (SELECT * FROM tl_loose
              WHERE k IN (SELECT k FROM tl_deed UNION ALL SELECT k FROM tl_owner))
        SELECT b.k, o.k AS other, bool_or(b.whole AND o.whole) AS near
        FROM b JOIN o USING (key) WHERE b.whole OR o.whole GROUP BY 1, 2""")


def decide(con: duckdb.DuckDBPyConnection, out: str = "tl_result",
           borrowers: str = "tl_borrower") -> None:  # fmt: skip
    """`out` (uid, result, parcel_uid, how, deed), one row per loan; parcel_uid only where tied."""
    # every deed that names a borrower or a name like theirs, once for each loan. `same`: a
    # borrower's very name receives it; takes, gives: a name like a borrower's does; took, gave:
    # a name that differs by no more than initials does
    con.execute(f"""CREATE OR REPLACE TEMP TABLE tl_act AS
        SELECT a.*, l.recorded_on AS loan_on,
               EXISTS (SELECT 1 FROM tl_town t WHERE t.uid = a.deed AND t.town = l.town) AS printed,
               NOT EXISTS (SELECT 1 FROM tl_town t WHERE t.uid = a.deed
                           AND t.town IS NOT NULL) AS no_town,
               EXISTS (SELECT 1 FROM tl_place p WHERE p.uid = a.deed AND p.town = l.town) AS placed
        FROM (SELECT b.uid, d.uid AS deed, any_value(d.recorded_on) AS deed_on,
                     bool_or(d.takes AND d.k = b.k) AS same, bool_or(d.takes) AS takes,
                     bool_or(d.gives) AS gives, bool_or(d.takes AND y.near) AS took,
                     bool_or(d.gives AND y.near) AS gave
              FROM {borrowers} b JOIN tl_like y ON y.k = b.k JOIN tl_deed d ON d.k = y.other
              GROUP BY 1, 2) a
        JOIN tl_loan l ON l.uid = a.uid""")  # noqa: S608
    # what a listed parcel's own tied deed says about the day of the loan. not_yet: somebody else
    # sold it later. gone: a borrower had given it away; it fits nobody, but counts as a parcel
    con.execute(f"""CREATE OR REPLACE TEMP TABLE tl_own AS
        SELECT l.uid, p.parcel_uid,
               bool_or(p.recorded_on > l.recorded_on AND NOT coalesce(a.gives, false)) AS not_yet,
               bool_or(p.recorded_on <= l.recorded_on AND a.gives AND NOT a.takes) AS gone
        FROM (SELECT DISTINCT b.uid, o.parcel_uid FROM {borrowers} b JOIN tl_like y ON y.k = b.k
              JOIN tl_owner o ON o.k = y.other) x
        JOIN tl_loan l USING (uid) JOIN tl_place p ON p.parcel_uid = x.parcel_uid
        LEFT JOIN tl_act a ON a.uid = l.uid AND a.deed = p.uid GROUP BY 1, 2""")  # noqa: S608
    con.execute(f"""CREATE OR REPLACE TEMP TABLE tl_fit AS
        SELECT DISTINCT l.uid, p.parcel_uid, 'deed' AS how, a.same AS exact,
               CASE WHEN a.same THEN a.deed END AS deed,
               CASE WHEN a.same THEN a.deed_on END AS deed_on
        FROM tl_loan l JOIN tl_act a USING (uid)
        JOIN tl_place p ON p.uid = a.deed AND p.town = l.town
        WHERE a.takes AND a.printed AND a.deed_on <= l.recorded_on
        UNION
        SELECT l.uid, o.parcel_uid, 'list', bool_or(o.k = b.k) AND NOT coalesce(any_value(w.gone),
               false), NULL, NULL
        FROM tl_loan l JOIN {borrowers} b USING (uid)
        JOIN tl_like y ON y.k = b.k JOIN tl_owner o ON o.k = y.other AND o.town = l.town
        LEFT JOIN tl_own w ON w.uid = l.uid AND w.parcel_uid = o.parcel_uid
        WHERE NOT coalesce(w.not_yet, false)
        GROUP BY 1, 2""")  # noqa: S608
    con.execute(f"""CREATE OR REPLACE TEMP TABLE tl_doubt AS
        SELECT uid, bool_or(takes AND NOT gave AND NOT placed AND deed_on <= loan_on) AS unknown,
               bool_or(takes AND NOT gave AND NOT placed AND deed_on > loan_on) AS later,
               bool_or(takes AND NOT gave AND deed_on > loan_on
                       AND deed_on <= loan_on + {SOON_DAYS}) AS soon,
               bool_or(gives AND NOT took AND (deed_on >= loan_on OR (NOT placed
                       AND deed_on > (SELECT day FROM tl_last)))) AS sold,
               max(deed_on) FILTER (gives AND NOT took AND NOT placed) AS last_out
        FROM tl_act WHERE printed OR no_town GROUP BY 1""")  # noqa: S608
    # the same day's deeds that may be the loan's own purchase, the buyer spelled in another way
    con.execute(f"""CREATE OR REPLACE TEMP TABLE tl_spelled AS
        WITH pairs AS (
            SELECT f.uid, f.parcel_uid, d.uid AS deed, x.w AS mine, y.w AS theirs,
                   coalesce(try_cast(n.instrument_number AS BIGINT) + 1
                            = try_cast(m.instrument_number AS BIGINT), false) AS beside
            FROM (SELECT uid, min(parcel_uid) AS parcel_uid FROM tl_fit GROUP BY 1
                  HAVING count(DISTINCT parcel_uid) = 1) f
            JOIN tl_docs m USING (uid) JOIN {borrowers} b USING (uid) JOIN tl_words x ON x.k = b.k
            JOIN tl_deed d ON d.recorded_on = m.recorded_on AND d.takes
            JOIN tl_docs n ON n.uid = d.uid
            JOIN tl_words y ON y.k = d.k),
        odd AS (SELECT DISTINCT uid, parcel_uid, deed, beside,
                list_filter(mine, lambda a: length(a) > 1 AND NOT list_contains(theirs, a)) AS a,
                list_filter(theirs, lambda a: length(a) > 1 AND NOT list_contains(mine, a)) AS b,
                levenshtein(array_to_string(mine, ' '), array_to_string(theirs, ' ')) <= 3 AS close
            FROM pairs WHERE beside OR list_has_any(mine, theirs))
        SELECT DISTINCT o.uid FROM odd o JOIN tl_loan l USING (uid)
        WHERE ((beside AND close) OR (len(a) = 1 AND len(b) = 1
                 AND least(length(a[1]), length(b[1])) >= 4
                 AND damerau_levenshtein(a[1], b[1]) = 1))
          AND NOT EXISTS (SELECT 1 FROM tl_place p
                          WHERE p.uid = o.deed AND p.parcel_uid = o.parcel_uid)
          AND NOT EXISTS (SELECT 1 FROM tl_act g
                          WHERE g.uid = o.uid AND g.deed = o.deed AND g.gives)
          AND (EXISTS (SELECT 1 FROM tl_town t WHERE t.uid = o.deed AND t.town = l.town)
               OR NOT EXISTS (SELECT 1 FROM tl_town t WHERE t.uid = o.deed
                              AND t.town IS NOT NULL))""")  # noqa: S608
    con.execute(f"""CREATE OR REPLACE TEMP TABLE {out} AS
        SELECT uid, result, CASE WHEN result = 'tied' THEN parcel_uid END AS parcel_uid,
               CASE WHEN result = 'tied' THEN how END AS how,
               CASE WHEN result = 'tied' THEN deed END AS deed
        FROM (SELECT l.uid, f.parcel_uid, f.how, f.deed, CASE
                WHEN l.uid IN (SELECT uid FROM tl_lots) THEN 'has a parcel already'
                WHEN l.town IS NULL THEN 'no single known town'
                WHEN l.uid NOT IN (SELECT uid FROM {borrowers}) THEN 'no usable borrower name'
                WHEN f.exact IS NOT TRUE THEN 'borrower is no known owner there'
                WHEN f.n > 1 THEN 'two or more parcels fit'
                WHEN x.unknown OR (x.later AND f.how = 'list')
                THEN 'a deed to the borrower has no known parcel'
                WHEN x.soon THEN 'borrower bought land there within 30 days'
                WHEN x.sold OR (f.how = 'deed' AND x.last_out >= f.deed_on)
                THEN 'borrower deeded land there away'
                WHEN l.uid IN (SELECT uid FROM tl_spelled)
                THEN 'a deed that day names a buyer much like the borrower'
                WHEN f.how = 'list' AND w.day > l.recorded_on
                THEN 'the owner list''s deed is newer than the loan'
                ELSE 'tied' END AS result
              FROM tl_loan l
              LEFT JOIN (SELECT uid, count(DISTINCT parcel_uid) AS n, bool_or(exact) AS exact,
                                min(parcel_uid) AS parcel_uid, max(deed) AS deed,
                                max(deed_on) AS deed_on,
                                string_agg(DISTINCT how, ' and ' ORDER BY how)
                                    FILTER (exact) AS how
                         FROM tl_fit GROUP BY 1) f USING (uid)
              LEFT JOIN tl_doubt x USING (uid)
              LEFT JOIN tl_newer w ON w.parcel_uid = f.parcel_uid)""")  # noqa: S608


def rows(con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """The instrument_parcel rows of a prepared and decided clerk."""
    last = con.execute("SELECT day FROM tl_last").fetchone()
    assert last is not None
    got = con.execute(f"""SELECT d.uid, r.parcel_uid, r.how, r.deed, d.legal_desc_raw,
            d.recorded_on,
            {{'instrument_uid': d.uid, 'number': d.instrument_number, 'book': d.book,
              'page': d.page}}, {", ".join("d." + c for c in PROVENANCE)}
        FROM tl_result r JOIN tl_docs d USING (uid) WHERE r.result = 'tied' ORDER BY 1
        """).fetchall()  # noqa: S608
    return [{"instrument_uid": uid, "parcel_uid": parcel, "method": METHOD,
             "evidence": {"label": LABEL, "rule": RULE, "mortgage": cite, "town": town,
                          "borrower_named_by": how, "deed_to_borrower": deed,
                          "owner_list_to": last[0].isoformat(), "parcels_that_fit": 1,
                          "recorded_on": on.isoformat()},
             **dict(zip(PROVENANCE, own, strict=True))}
            for uid, parcel, how, deed, town, on, cite, *own in got]  # fmt: skip


def counts(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    got = dict(con.execute("SELECT result, count(*) FROM tl_result GROUP BY 1").fetchall())
    return {r: got.get(r, 0) for r in RESULTS}


def check(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, int]]:
    """The rule against facts it does not use (module docstring). A co-borrower 'differs' when
    no owner or deed of the parcel prints the same name: a new spelling, a married name and a
    wrong parcel all count against the rule."""
    con.execute("BEGIN")
    try:  # the loans the same-day rule tied, as if their deeds had never been recorded
        con.execute("""CREATE TEMP TABLE tl_truth AS SELECT uid, parcel_uid, deed FROM tl_lots
            WHERE deed IS NOT NULL QUALIFY count(*) OVER (PARTITION BY uid) = 1""")
        con.execute("DELETE FROM tl_lots WHERE deed IS NOT NULL")
        for table in ("tl_deed", "tl_place"):
            con.execute(f"DELETE FROM {table} WHERE uid IN (SELECT deed FROM tl_truth)")  # noqa: S608
        decide(con, "tl_hidden")
        hidden = con.execute("""SELECT count(*), count(*) FILTER (r.parcel_uid = t.parcel_uid)
            FROM tl_hidden r JOIN tl_truth t USING (uid) WHERE r.result = 'tied'""").fetchone()
        lost = con.execute("""SELECT count(*), count(*) FILTER (r.result <> 'tied')
            FROM tl_hidden r JOIN tl_truth t USING (uid)
            WHERE r.uid IN (SELECT uid FROM tl_borrower) AND NOT EXISTS (SELECT 1 FROM tl_fit f
                WHERE f.uid = r.uid AND f.parcel_uid = t.parcel_uid AND f.exact)""").fetchone()
    finally:
        con.execute("ROLLBACK")
    con.execute("""CREATE OR REPLACE TEMP TABLE tl_first AS
        SELECT uid, min(k) AS k FROM tl_borrower WHERE k NOT LIKE 'org:%'
        GROUP BY 1 HAVING count(*) >= 2""")
    decide(con, "tl_one", borrowers="tl_first")
    second = con.execute("""
        WITH held AS (SELECT DISTINCT parcel_uid, k FROM (
                SELECT parcel_uid, k FROM tl_owner UNION ALL
                SELECT p.parcel_uid, d.k FROM tl_deed d JOIN tl_place p USING (uid) WHERE d.takes)
            WHERE k NOT LIKE 'org:%'),
        two AS (SELECT parcel_uid FROM held GROUP BY 1 HAVING count(*) >= 2)
        SELECT count(*), count(*) FILTER (EXISTS (SELECT 1 FROM tl_borrower b
                JOIN held h ON h.parcel_uid = r.parcel_uid AND h.k = b.k
                WHERE b.uid = r.uid AND b.k <> f.k))
        FROM tl_one r JOIN tl_first f USING (uid) JOIN two USING (parcel_uid)
        WHERE r.result = 'tied'""").fetchone()
    assert hidden is not None
    assert lost is not None
    assert second is not None
    return {"hidden deed": {"checked": hidden[0], "right": hidden[1]},
            "land not found": {"checked": lost[0], "right": lost[1]},
            "second borrower": {"checked": second[0], "right": second[1]}}  # fmt: skip


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print, save: bool = True,
        measure: bool = False) -> dict[str, dict[str, Any]]:  # fmt: skip
    listed = load()
    if unknown := sorted(set(only or ()) - set(listed)):
        raise SystemExit(f"{unknown[0]}: not in config/{CONFIG}")
    chosen = sorted(only or listed)
    if save:
        approved = [s for s in chosen if listed[s].approved]
        for source_id in (waiting := [s for s in chosen if s not in approved]):
            old = lake / source_id / "instrument_parcel" / FILE
            still = f"; links of an earlier run are still in {old}" if old.exists() else ""
            log(f"{source_id}: left out, the owner has not approved this rule for it{still}")
        if not approved or (only and waiting):
            raise SystemExit(f"config/{CONFIG}: the owner has not approved this rule for "
                             f"{', '.join(waiting)}; nothing written")  # fmt: skip
        chosen = approved
    out: dict[str, dict[str, Any]] = {}
    for source_id in chosen:
        spec = listed[source_id]
        for src in (source_id, spec.parcels):
            if save and not any((lake / src / "_parts").glob("*.json")):
                raise SystemExit(
                    f"{src}: no list of finished parts in {lake} (equity.lake_sync "
                    "pull-state), so a missing one would not show; nothing written"
                )
        con = duckdb.connect()
        try:
            prepare(con, lake, source_id, spec)
            decide(con)
            out[source_id] = dict(counts(con))
            new = rows(con) if save else []
            log(f"{source_id}: " + "; ".join(f"{k} {v:,}" for k, v in out[source_id].items()))
            if measure:
                out[source_id]["check"] = check(con)
                for fact, n in out[source_id]["check"].items():
                    share = 100 * n["right"] / n["checked"] if n["checked"] else 0
                    log(f"  {fact}: {n['right']:,} of {n['checked']:,} right ({share:.1f}%)")
        finally:
            con.close()
        if save:
            write_rows(new, lake / source_id, FILE)
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.town_loans")
    ap.add_argument("command", choices=("run", "report", "check"),
                    help="run writes, once approved; report counts; check measures")  # fmt: skip
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help=f"a source_id from config/{CONFIG} (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    run(args.lake, args.source, save=args.command == "run", measure=args.command == "check")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
