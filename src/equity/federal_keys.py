"""Keys that tie a federal record to a person, a company or a property, each with a control
that measures how often it is wrong (config/federal_keys.yaml, docs/federal_keys.md).

    uv run python -m equity.federal_keys run --remote              # every key, from storage
    uv run python -m equity.federal_keys run --key ein --lake data/lake

  docket     a federal judgment and its docket, by court and case number
  two_names  two people named together on a record who co-own one parcel
  ein        a Texas taxpayer and a federal filer, by the EIN inside the taxpayer number
  recorded   a federal judgment entered again at a county, by debtor, creditor, amount and date
  printed    a federal case number printed in a county's index

One row per match: the two records' refs, the names as each prints them, the fields that
matched and a grade (proven, likely, possible). Each key also runs against pairs that cannot
be right (the wrong court, a number off by one, couples or creditors shuffled) and reports the
matches it still finds. Exact comparisons only: no AI, nothing scored or guessed.

Output (private, never committed): data/derived/federal_keys/<key>.parquet and summary.json.
Remote reads take only the columns used, kept under in/ so a second run downloads nothing.
"""

# ruff: noqa: S608 (SQL is built from the repo's own config and column lists)
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load
from equity.matching.entities import org_key_macro
from equity.search_index import FileSource, RemoteSource

CONFIG = "federal_keys.yaml"
OUT = Path("data/derived/federal_keys")
COLS = {
    "court_case": ("case_uid", "court_id", "case_number_norm", "filed_on", "nature_of_suit"),
    "case_party": ("case_uid", "party_id", "role"),
    "party": ("party_id", "raw_name", "party_kind"),
    "judgment": ("judgment_uid", "case_uid", "entered_on", "principal"),
    "judgment_obligor": ("judgment_uid", "party_id"),
    "owner_snapshot": ("parcel_uid", "party_id"),
    "business": ("sos_id", "name", "status"),
    "instrument": ("instrument_uid", "doc_type", "recorded_on", "legal_desc_raw"),
    "instrument_party": ("instrument_uid", "party_id", "role"),
}
DATES = {"filed_on": "DATE", "entered_on": "DATE", "recorded_on": "DATE",
         "principal": "DECIMAL(14,2)"}  # fmt: skip
SUFFIXES = "('JR', 'SR', 'II', 'III', 'IV', 'V', '2ND', '3RD')"
NOT_NAMES = "('AND', 'OR', 'ETAL', 'ET', 'AL', 'UX', 'VIR', 'TR', 'TRUSTEE', 'TTEE', 'MR', 'MRS', 'MS', 'DR', 'THE', 'OF')"  # noqa: E501
MACROS = f"""
CREATE OR REPLACE MACRO toks(n) AS list_sort(list_distinct(list_filter(string_split(trim(
    regexp_replace(replace(upper(coalesce(n, '')), '''', ''), '[^A-Z0-9]+', ' ', 'g')), ' '),
    lambda w: w <> '' AND w NOT IN {NOT_NAMES})));
-- the words of two or more letters, the initials and the JR/SR of a name, each sorted
CREATE OR REPLACE MACRO full_key(n) AS array_to_string(list_filter(toks(n),
    lambda w: length(w) > 1 AND w NOT IN {SUFFIXES}), ' ');
CREATE OR REPLACE MACRO initials(n) AS array_to_string(list_filter(toks(n),
    lambda w: length(w) = 1 AND w <> 'V'), '');
CREATE OR REPLACE MACRO suffix(n) AS array_to_string(list_filter(toks(n),
    lambda w: w IN {SUFFIXES}), ' ');
CREATE OR REPLACE MACRO agree(a, b) AS a = '' OR b = '' OR a = b;
CREATE OR REPLACE MACRO squash(n) AS regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]', '', 'g');
-- the United States is a party to thousands of cases: its name ties no two records together
CREATE OR REPLACE MACRO is_us(n) AS starts_with(squash(n), 'UNITEDSTATES')
    OR squash(n) IN ('US', 'USA', 'USOFA');
-- a name the court file cuts at about 30 letters, against the docket's full name: one starts
-- the other, or the surname before the comma (3 letters or more) is a whole word of it
CREATE OR REPLACE MACRO cut(n) AS regexp_replace(upper(coalesce(n, '')),
    ',?\\s+ET\\.?\\s*AL\\.?.*$', '');
CREATE OR REPLACE MACRO same_side(short, full_) AS coalesce(length(squash(cut(short))) >= 3 AND (
    starts_with(squash(full_), squash(cut(short)))
    OR starts_with(squash(cut(short)), squash(cut(full_)))
       AND length(squash(cut(full_))) >= 3
    OR length(squash(split_part(cut(short), ',', 1))) >= 3
       AND list_has_all(toks(full_), toks(split_part(cut(short), ',', 1)))), false);
"""


class Reader:
    """Current rows of a source's table, only the columns in COLS: from a local lake folder
    when it holds the source, else (with a store) over HTTPS, kept in `cache`."""

    def __init__(self, con: duckdb.DuckDBPyConnection, lake: Path, cache: Path,
                 store: Any = None) -> None:  # fmt: skip
        self.con, self.local, self.cache = con, FileSource(lake), cache
        self.remote = RemoteSource(store) if store is not None else None

    def table(self, source: str, table: str) -> str:
        """SQL that reads the table ('source_id' added); empty when nothing holds it."""
        cols = COLS[table]
        kept = self.cache / f"{source}.{table}.parquet"
        files = self.local.files(source, table)
        if not files and kept.exists():
            return f"(FROM read_parquet('{kept.as_posix()}'))"
        remote = not files and self.remote is not None
        if remote and self.remote is not None:
            files = self.remote.files(source, table)
        if not files:
            typed = ", ".join(f"NULL::{DATES.get(c, 'VARCHAR')} AS {c}" for c in cols)
            return f"(SELECT {typed}, '{source}' AS source_id WHERE false)"
        paths = "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in files) + "]"
        have = {r[0] for r in self.con.execute(
            f"DESCRIBE SELECT * FROM read_parquet({paths[: paths.find(',')] + ']' if ',' in paths else paths})"  # noqa: E501
        ).fetchall()}  # fmt: skip
        pick = ", ".join(f"{c}::{DATES.get(c, 'VARCHAR')} AS {c}" if c in have
                         else f"NULL::{DATES.get(c, 'VARCHAR')} AS {c}" for c in cols)  # fmt: skip
        where = "WHERE superseded_at IS NULL" if "superseded_at" in have else ""
        sql = (f"(SELECT {pick}, '{source}' AS source_id "
               f"FROM read_parquet({paths}, union_by_name = true) {where})")  # fmt: skip
        if not remote:
            return sql
        self.cache.mkdir(parents=True, exist_ok=True)
        part = kept.with_suffix(".part")
        self.con.execute(f"COPY {sql} TO '{part.as_posix()}' (FORMAT parquet)")
        part.rename(kept)
        return f"(FROM read_parquet('{kept.as_posix()}'))"

    def view(self, name: str, sources: Iterable[str], table: str) -> None:
        parts = [f"SELECT * FROM {self.table(s, table)}" for s in sources]
        self.con.execute(f"CREATE OR REPLACE TEMP VIEW {name} AS {' UNION ALL '.join(parts)}")


Summary = dict[str, Any]


def _one(con: duckdb.DuckDBPyConnection, sql: str) -> Any:
    row = con.execute(sql).fetchone()
    return row[0] if row else None


def _pct(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 2) if whole else None


def _rare(con: duckdb.DuckDBPyConnection, common: list[str]) -> None:
    """rare(words): the words of four letters or more that are not listed as common."""
    words = ", ".join("'" + w.replace("'", "''") + "'" for w in common)
    con.execute(f"""CREATE OR REPLACE MACRO rare(ws) AS
        list_filter(ws, lambda w: length(w) >= 4 AND w NOT IN ({words}))""")


def _sides(r: Reader, name: str, sources: list[str]) -> None:
    """`name`: one row per case with its creditor-side and debtor-side names."""
    r.view("v_case", sources, "court_case")
    r.view("v_cp", sources, "case_party")
    r.view("v_party", sources, "party")
    r.con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {name} AS
        WITH p AS (SELECT source_id, party_id, any_value(raw_name) AS n
                   FROM v_party GROUP BY ALL),
        s AS (SELECT c.source_id, c.case_uid,
                     string_agg(DISTINCT n, ' ; ' ORDER BY n)
                       FILTER (role IN ('plaintiff', 'creditor')) AS creditor,
                     string_agg(DISTINCT n, ' ; ' ORDER BY n)
                       FILTER (role IN ('defendant', 'debtor')) AS debtor
              FROM v_cp c JOIN p USING (source_id, party_id) GROUP BY ALL)
        SELECT source_id, case_uid, any_value(court_id) AS court_id,
               any_value(case_number_norm) AS number, min(filed_on) AS filed_on,
               any_value(nature_of_suit) AS nature_of_suit,
               any_value(creditor) AS creditor, any_value(debtor) AS debtor
        FROM v_case LEFT JOIN s USING (source_id, case_uid) GROUP BY ALL
    """)


def _federal(r: Reader, cfg: dict[str, Any]) -> None:
    """fed (judgments) and dockets, shared by docket, recorded and printed."""
    _sides(r, "fed_case", cfg["docket"]["judgments"])
    r.view("v_j", cfg["docket"]["judgments"], "judgment")
    r.con.execute("""
        CREATE OR REPLACE TEMP TABLE fed AS
        SELECT f.*, j.entered_on, j.principal FROM fed_case f JOIN (
            SELECT source_id, case_uid, min(entered_on) AS entered_on,
                   max(principal) AS principal FROM v_j GROUP BY ALL) j USING (source_id, case_uid)
    """)
    _sides(r, "dockets", cfg["docket"]["dockets"])


def docket(r: Reader, cfg: dict[str, Any]) -> Summary:
    con = r.con
    _federal(r, cfg)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE pairs AS
        SELECT f.source_id || ':' || f.case_uid AS record_a, d.source_id || ':' || d.case_uid
                 AS record_b, f.court_id, f.number, f.entered_on, f.debtor AS debtor_a,
               d.debtor AS debtor_b, f.creditor AS creditor_a, d.creditor AS creditor_b,
               same_side(f.debtor, d.debtor) AS debtor_ok,
               same_side(f.creditor, d.creditor) AND NOT is_us(f.creditor) AS creditor_ok
        FROM fed f JOIN dockets d ON d.court_id = f.court_id AND d.number = f.number
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE m_docket AS
        SELECT CASE WHEN debtor_ok OR creditor_ok THEN 'proven' ELSE 'possible' END AS grade,
               record_a, record_b, * EXCLUDE (record_a, record_b, debtor_ok, creditor_ok),
               list_filter(['court', 'case_number', CASE WHEN debtor_ok THEN 'debtor_name' END,
                            CASE WHEN creditor_ok THEN 'creditor_name' END],
                           lambda x: x IS NOT NULL) AS matched
        FROM pairs
    """)
    # the same number in another court: the names should not agree
    wrong = con.execute("""
        SELECT count(*), count(*) FILTER (ok) FROM (
            SELECT same_side(f.debtor, d.debtor) OR same_side(f.creditor, d.creditor)
                   AND NOT is_us(f.creditor) AS ok
            FROM fed f JOIN dockets d ON d.number = f.number AND d.court_id <> f.court_id
            ORDER BY hash(f.case_uid || d.case_uid) LIMIT 200000)
    """).fetchone() or (0, 0)
    both = _one(con, "SELECT count(*) FROM pairs WHERE debtor_ok AND creditor_ok")
    return {"judgments": _one(con, "SELECT count(*) FROM fed"),
            "matched_judgments": _one(con, "SELECT count(DISTINCT record_a) FROM pairs"),
            "both_names_agree": both,
            "control_wrong_court": {"pairs": wrong[0], "a_name_agrees": wrong[1],
                                    "pct": _pct(wrong[1], wrong[0])}}  # fmt: skip


# People on a record or a parcel, one row per name key.
PEOPLE = """
    SELECT DISTINCT {ref}, raw_name, full_key(raw_name) AS k, initials(raw_name) AS i,
           suffix(raw_name) AS x
    FROM {src} WHERE party_kind IS DISTINCT FROM 'org' AND contains(full_key(raw_name), ' ')
"""
OK = ("agree(a.i, x.i) AND agree(b.i, y.i) AND agree(a.x, x.x) AND agree(b.x, y.x)")  # fmt: skip


def _owners(r: Reader, out: str, source: str, county: str | None = None) -> None:
    r.view("v_own", [source], "owner_snapshot")
    r.view("v_party", [source], "party")
    where = f"WHERE starts_with(parcel_uid, '{county}')" if county else ""
    people = PEOPLE.format(ref="parcel_uid, party_id",
                           src=f"(FROM v_own JOIN v_party USING (party_id) {where})")  # fmt: skip
    r.con.execute(f"CREATE OR REPLACE TEMP TABLE {out} AS {people}")


def _couples(con: duckdb.DuckDBPyConnection, out: str, people: str) -> None:
    """`out`(g, rec, a, b): records of `people`(rec, g, k, i, x, raw_name) naming exactly two
    different people, and `out`_mix: the same first names with another couple's second name.
    Couples are mixed inside their group g and, when the two share a surname, only with
    couples that share the same one, so the control keeps the family names of the place."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {out} AS
        SELECT g, rec, min_by(p, p.k) AS a, max_by(p, p.k) AS b,
               coalesce(array_to_string(list_sort(list_intersect(
                 string_split(min(p.k), ' '), string_split(max(p.k), ' '))), ' '), '') AS fam
        FROM (SELECT g, rec, struct_pack(k := k, i := i, x := x, n := raw_name) AS p
              FROM {people}) GROUP BY g, rec HAVING count(DISTINCT p.k) = 2 AND count(*) = 2
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {out}_mix AS
        WITH s AS (SELECT *, row_number() OVER w AS n, count(*) OVER (PARTITION BY g, fam) AS c
                   FROM {out} WINDOW w AS (PARTITION BY g, fam ORDER BY hash(rec)))
        SELECT s.g, s.rec, s.a, t.b FROM s JOIN s t
          ON t.g = s.g AND t.fam = s.fam AND t.n = s.n % s.c + 1
        WHERE s.c > 1 AND t.b.k <> s.a.k AND t.b.k <> s.b.k
    """)


def _hits(con: duckdb.DuckDBPyConnection, out: str, couples: str, where: str) -> None:
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {out} AS
        SELECT DISTINCT c.g, c.rec, x.parcel_uid, x.party_id AS owner_1, y.party_id AS owner_2,
               a.n AS name_1, x.raw_name AS owner_name_1, b.n AS name_2,
               y.raw_name AS owner_name_2,
               a.i <> '' AND b.i <> '' AND a.i = x.i AND b.i = y.i AS same_initials
        FROM {couples} c JOIN own x ON x.k = c.a.k JOIN own y
          ON y.parcel_uid = x.parcel_uid AND y.k = c.b.k WHERE {where} AND {OK}
    """)


def _rate(con: duckdb.DuckDBPyConnection, couples: str, where: str, hits: str) -> Summary:
    """Of the records in `where`, how many match, and of the shuffled ones, how many still do;
    wrong_pct is the shuffled rate over the real one."""
    out: Summary = {}
    n = _one(con, f"SELECT count(DISTINCT rec) FROM {couples} WHERE {where}")
    mix = _one(con, f"SELECT count(DISTINCT rec) FROM {couples}_mix WHERE {where}")
    for label, cond in (("all", "true"), ("same_initials", "same_initials")):
        m = _one(con, f"SELECT count(DISTINCT rec) FROM {hits} WHERE {cond}")
        w = _one(con, f"SELECT count(DISTINCT rec) FROM {hits}_mix WHERE {cond}")
        out[label] = {"matched": m, "shuffled_matched": w,
                      "wrong_pct": _pct(n * w / mix, m) if mix else None}  # fmt: skip
    return {"records": n, "shuffled": mix, **out}


def _measured(rate: Summary, limit: float, least: int) -> str:
    """likely only when at least `least` records matched and every control is at the limit."""
    pcts = [rate["wrong_pct"], *(c["wrong_pct"] for c in rate.get("controls", {}).values())]
    ok = rate["matched"] >= least and all(p is not None and p <= limit for p in pcts)
    return "likely" if ok else "possible"


def two_names(r: Reader, cfg: dict[str, Any]) -> Summary:
    con, spec = r.con, cfg["two_names"]
    limit, least = float(cfg["max_wrong_pct"]), int(spec["min_matched"])
    con.execute("""CREATE OR REPLACE TEMP TABLE tn (basis VARCHAR, src VARCHAR, own_src VARCHAR,
        rec VARCHAR, parcel_uid VARCHAR, owner_1 VARCHAR, owner_2 VARCHAR, name_1 VARCHAR,
        owner_name_1 VARCHAR, name_2 VARCHAR, owner_name_2 VARCHAR, same_initials BOOLEAN)""")
    grades: list[tuple[str, str, bool, str]] = []
    out: Summary = {}

    def keep(basis: str, src: str, own: str) -> None:
        con.execute(
            """INSERT INTO tn SELECT ?, ?, ?, rec, parcel_uid, owner_1, owner_2, name_1,
            owner_name_1, name_2, owner_name_2, same_initials FROM hit""",
            [basis, src, own],
        )

    def pool(basis: str, rates: dict[str, Summary]) -> Summary:
        """Both middle initials agree: few per place, so measured over all of them."""
        n = {k: sum(x["same_initials"][k] for x in rates.values())
             for k in ("matched", "shuffled_matched")}  # fmt: skip
        wrong = sum(x["records"] * x["same_initials"]["shuffled_matched"] / x["shuffled"]
                    for x in rates.values() if x["shuffled"])  # fmt: skip
        s: Summary = {**n, "wrong_pct": _pct(wrong, n["matched"])}
        s["grade"] = _measured(s, limit, least)
        grades.extend((basis, own, True, s["grade"]) for own in rates)
        return {"by_place": rates, "both_initials_agree": s}

    rates: dict[str, Summary] = {}
    if spec.get("parcels"):
        src = spec["bankruptcies"]
        r.view("v_case", [src], "court_case")
        r.view("v_cp", [src], "case_party")
        r.view("v_party", [src], "party")
        con.execute("CREATE OR REPLACE TEMP TABLE filers AS " + PEOPLE.format(
            ref="g, rec", src="""(SELECT c.court_id AS g, c.case_uid AS rec, p.raw_name,
              p.party_kind FROM v_cp x JOIN v_case c USING (case_uid) JOIN v_party p
              USING (party_id) WHERE x.role = 'debtor')"""))  # fmt: skip
        _couples(con, "couple", "filers")
        for parcels, at in spec["parcels"].items():
            _owners(r, "own", parcels)
            home = "g IN (" + ", ".join(f"'{c}'" for c in at["courts"]) + ")"
            near = "g IN (" + ", ".join(f"'{c}'" for c in at["near"]) + ")"
            far = f"left(g, 2) <> '{at['courts'][0][:2]}'"
            _hits(con, "hit", "couple", home)
            _hits(con, "hit_mix", "couple_mix", home)
            rate = _rate(con, "couple", home, "hit")
            controls: Summary = {}
            for label, other in (("near_courts", near), ("other_states", far)):
                _hits(con, "ctl", "couple", other)
                n = _one(con, f"SELECT count(*) FROM couple WHERE {other}")
                m = _one(con, "SELECT count(DISTINCT rec) FROM ctl")
                controls[label] = {"records": n, "matched": m, "wrong_pct": _pct(
                    rate["records"] * m / n, rate["all"]["matched"]) if n else None}  # fmt: skip
            rate["all"]["controls"] = controls
            rate["all"]["grade"] = _measured(rate["all"], limit, least)
            grades.append(("joint_bankruptcy", parcels, False, rate["all"]["grade"]))
            keep("joint_bankruptcy", src, parcels)
            rates[parcels] = rate
        out["bankruptcies"] = pool("joint_bankruptcy", rates)
    rates = {}
    for src, at in (spec.get("judgments") or {}).items():
        r.view("v_j", [src], "judgment_obligor")
        r.view("v_party", [src], "party")
        con.execute("CREATE OR REPLACE TEMP TABLE filers AS " + PEOPLE.format(
            ref="g, rec", src="""(SELECT '' AS g, judgment_uid AS rec, raw_name, party_kind
              FROM v_j JOIN v_party USING (party_id))"""))  # fmt: skip
        _couples(con, "couple", "filers")
        _owners(r, "own", at["parcels"], at.get("county"))
        _hits(con, "hit", "couple", "true")
        _hits(con, "hit_mix", "couple_mix", "true")
        rate = _rate(con, "couple", "true", "hit")
        rate["all"]["grade"] = _measured(rate["all"], limit, least)
        grades.append(("judgment", at["parcels"], False, rate["all"]["grade"]))
        keep("judgment", src, at["parcels"])
        rates[at["parcels"]] = rate
    out["judgments"] = pool("judgment", rates)
    con.execute("CREATE OR REPLACE TEMP TABLE g (basis VARCHAR, own_src VARCHAR, "
                "same_initials BOOLEAN, grade VARCHAR)")  # fmt: skip
    if grades:
        con.executemany("INSERT INTO g VALUES (?, ?, ?, ?)", grades)
    con.execute("""CREATE OR REPLACE TEMP TABLE m_two_names AS
        SELECT CASE WHEN g.grade = 'likely' OR p.grade = 'likely' THEN 'likely' ELSE 'possible'
                 END AS grade, src || ':' || rec AS record_a, parcel_uid AS record_b, tn.basis,
               tn.own_src || ':' || owner_1 AS owner_1,
               tn.own_src || ':' || owner_2 AS owner_2,
               name_1, owner_name_1, name_2, owner_name_2,
               CASE WHEN tn.same_initials THEN ['both_full_names', 'both_middle_initials']
                    ELSE ['both_full_names'] END AS matched
        FROM tn JOIN g ON g.basis = tn.basis AND g.own_src = tn.own_src AND NOT g.same_initials
        LEFT JOIN g p ON p.basis = tn.basis AND p.own_src = tn.own_src AND p.same_initials
          AND tn.same_initials""")
    return out


def ein(r: Reader, cfg: dict[str, Any]) -> Summary:
    con, spec = r.con, cfg["ein"]
    r.view("v_tx", spec["taxpayers"], "business")
    r.view("v_ein", spec["einholders"], "business")
    # only an 11-digit number with the EIN prefix is read; nothing else leaves this statement
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE tx AS
        SELECT DISTINCT source_id, sos_id, name, substr(num, 2, 9) AS ein FROM (
            SELECT *, regexp_extract(sos_id, '(?:^|:)([0-9]{{11}})(?:\\|[0-9]+)?$', 1) AS num
            FROM v_tx)
        WHERE starts_with(num, '{spec["first_digit"]}')
    """)
    con.execute("""CREATE OR REPLACE TEMP TABLE holder AS SELECT DISTINCT source_id, sos_id, name,
        regexp_extract(sos_id, '^EIN:([0-9]{9})$', 1) AS ein FROM v_ein
        WHERE regexp_matches(sos_id, '^EIN:[0-9]{9}$')""")
    q = """SELECT t.source_id || ':' || t.sos_id AS record_a, h.source_id || ':' || h.sos_id
             AS record_b, t.ein, t.name AS name_a, h.name AS name_b,
             org_key(t.name) = org_key(h.name) AS same_name,
             len(list_filter(list_intersect(toks(t.name), toks(h.name)),
                 lambda w: length(w) > 2 AND w NOT IN ('INC', 'LLC', 'CORP', 'LTD', 'TEXAS',
                 'COMPANY', 'GROUP', 'SERVICES'))) > 0 AS shares_word
           FROM tx t JOIN holder h ON h.ein = {ein}"""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE m_ein AS
        SELECT CASE WHEN same_name THEN 'proven' WHEN shares_word THEN 'likely'
                    ELSE 'possible' END AS grade, record_a, record_b, ein, name_a, name_b,
               CASE WHEN same_name THEN ['ein', 'name'] WHEN shares_word THEN ['ein', 'a_name_word']
                    ELSE ['ein'] END AS matched FROM ({q.format(ein="t.ein")})""")
    off = con.execute(f"""SELECT count(DISTINCT ein), count(DISTINCT ein) FILTER (same_name),
        count(DISTINCT ein) FILTER (shares_word) FROM ({
        q.format(ein="lpad(((t.ein::BIGINT + 1) % 1000000000)::VARCHAR, 9, '0')")
    })""").fetchone()
    a, b, c = off or (0, 0, 0)
    by = con.execute("""SELECT split_part(record_a, ':', 1), split_part(record_b, ':', 1),
        count(DISTINCT ein), count(DISTINCT ein) FILTER (grade = 'proven'),
        count(DISTINCT ein) FILTER (grade <> 'possible') FROM m_ein GROUP BY ALL ORDER BY ALL
        """).fetchall()
    return {"taxpayers_read": _one(con, "SELECT count(DISTINCT ein) FROM tx"),
            "shared_eins": {f"{x} + {y}": {"eins": n, "same_name": s, "same_or_shared_word": w}
                            for x, y, n, s, w in by},
            "control_off_by_one": {"eins": a, "same_name": b, "same_name_pct": _pct(b, a),
                                   "shares_word": c, "shares_word_pct": _pct(c, a)}}  # fmt: skip


def recorded(r: Reader, cfg: dict[str, Any]) -> Summary:
    con, spec = r.con, cfg["recorded"]
    _federal(r, cfg)
    _rare(con, spec["common_words"])
    # the docket's full names stand in for the court file's cut ones when it has them
    con.execute("""
        CREATE OR REPLACE TEMP TABLE ff AS
        SELECT f.source_id || ':' || f.case_uid AS ref, f.court_id, f.number, f.entered_on,
               f.principal, coalesce(d.debtor, f.debtor) AS debtor,
               coalesce(d.creditor, f.creditor) AS creditor,
               rare(list_distinct(list_concat(toks(d.creditor), toks(f.creditor)))) AS cw
        FROM fed f LEFT JOIN (SELECT court_id, number, min(debtor) AS debtor, min(creditor)
          AS creditor FROM dockets GROUP BY ALL) d USING (court_id, number)
    """)
    con.execute("""CREATE OR REPLACE TEMP TABLE m_recorded (grade VARCHAR, record_a VARCHAR,
        record_b VARCHAR, debtor_a VARCHAR, debtor_b VARCHAR, creditor_a VARCHAR,
        creditor_b VARCHAR, amount_a DECIMAL(14,2), amount_b DECIMAL(14,2), entered_a DATE,
        entered_b DATE, matched VARCHAR[])""")
    out: Summary = {}
    for src, courts in spec["counties"].items():
        _sides(r, "cty_case", [src])
        r.view("v_j", [src], "judgment")
        r.view("v_cp", [src], "case_party")
        r.view("v_party", [src], "party")
        con.execute("""CREATE OR REPLACE TEMP TABLE cty AS
            SELECT j.judgment_uid, j.entered_on, j.principal, c.case_uid, c.creditor,
                   toks(c.creditor) AS cw, p.raw_name AS debtor, full_key(p.raw_name) AS k,
                   initials(p.raw_name) AS i, suffix(p.raw_name) AS x
            FROM v_j j JOIN cty_case c USING (case_uid) JOIN v_cp x USING (case_uid)
            JOIN v_party p USING (party_id)
            WHERE x.role IN ('defendant', 'debtor') AND full_key(p.raw_name) <> ''""")
        con.execute("""CREATE OR REPLACE TEMP TABLE fc AS
            SELECT *, full_key(debtor) AS k, initials(debtor) AS i, suffix(debtor) AS x,
                   row_number() OVER (ORDER BY hash(ref)) AS n, count(*) OVER () AS c
            FROM ff WHERE list_contains(?, court_id) AND contains(full_key(debtor), ' ')
            """, [courts])  # fmt: skip
        # creditors shuffled: each federal case takes the next one's creditor
        con.execute("""CREATE OR REPLACE TEMP TABLE fc_mix AS SELECT f.* REPLACE (g.cw AS cw)
            FROM fc f JOIN fc g ON g.n = f.n % f.c + 1""")
        q = """SELECT DISTINCT f.ref, c.judgment_uid, f.debtor AS debtor_a, c.debtor AS debtor_b,
                 f.creditor AS creditor_a, c.creditor AS creditor_b, f.principal AS amount_a,
                 c.principal AS amount_b, f.entered_on AS entered_a, c.entered_on AS entered_b
               FROM {fed} f JOIN cty c ON c.k = f.k AND agree(c.i, f.i) AND agree(c.x, f.x)
               WHERE list_has_any(c.cw, f.cw)
                 AND c.entered_on BETWEEN f.entered_on AND f.entered_on + {days}"""
        # the court file rounds to the nearest $1,000: allow $500 beside the percentage
        amount = f"abs(amount_a - amount_b) <= greatest(500, amount_a * {spec['amount_pct']} / 100)"
        days = int(spec["max_days"])
        con.execute(f"""INSERT INTO m_recorded SELECT CASE WHEN {amount} THEN 'likely'
            ELSE 'possible' END, ref, '{src}:' || judgment_uid, debtor_a, debtor_b, creditor_a,
            creditor_b, amount_a, amount_b, entered_a, entered_b,
            CASE WHEN {amount} THEN ['debtor', 'creditor_word', 'date', 'amount']
                 ELSE ['debtor', 'creditor_word', 'date'] END
            FROM ({q.format(fed="fc", days=days)})""")
        n: list[int] = [
            _one(con, f"SELECT count(DISTINCT ref) FROM ({q.format(fed=t, days=days)}) WHERE {c}")
            for t in ("fc", "fc_mix") for c in (amount, "true")]  # fmt: skip
        out[src] = {"federal_judgments": _one(con, "SELECT count(*) FROM fc"),
                    "matched_with_amount": n[0], "matched_without_amount": n[1],
                    "control_shuffled_creditor": {"with_amount": n[2],
                                                  "without_amount": n[3]}}  # fmt: skip
    return out


# yy (CV|MC) number with an optional office before it, as US district courts print them.
PRINTED = r"(?:^|[^0-9A-Z])(?:([0-9]):)?([0-9]{2})\s?-?\s?(CV|MC)\s?-?\s?([0-9]{1,5})(?:[^0-9]|$)"


def printed(r: Reader, cfg: dict[str, Any]) -> Summary:
    con = r.con
    _federal(r, cfg)
    con.execute("""CREATE OR REPLACE TEMP TABLE nums AS SELECT source_id || ':' || case_uid AS ref,
        court_id, split_part(number, ':', 1) AS office, split_part(number, ':', 2) AS core,
        list_distinct(list_concat(toks(debtor), toks(creditor))) AS w, debtor, creditor,
        filed_on FROM (FROM fed_case UNION ALL BY NAME FROM dockets)""")
    _rare(con, cfg["recorded"]["common_words"])
    con.execute("""CREATE OR REPLACE TEMP TABLE m_printed (grade VARCHAR, record_a VARCHAR,
        record_b VARCHAR, printed VARCHAR, names_a VARCHAR, names_b VARCHAR, matched VARCHAR[])
        """)
    out: Summary = {}
    for src, courts in cfg["printed"]["recorders"].items():
        r.view("v_i", [src], "instrument")
        r.view("v_ip", [src], "instrument_party")
        r.view("v_party", [src], "party")
        con.execute(f"""CREATE OR REPLACE TEMP TABLE pr AS
            WITH n AS (SELECT instrument_uid, recorded_on, legal_desc_raw,
                regexp_extract(upper(legal_desc_raw), '{PRINTED}', ['office', 'yy', 't', 'num'])
                  AS g FROM v_i WHERE regexp_matches(upper(legal_desc_raw), '{PRINTED}'))
            SELECT n.instrument_uid, any_value(recorded_on) AS recorded_on,
                   any_value(regexp_extract(upper(legal_desc_raw), '{PRINTED}', 0)) AS printed,
                   any_value(g.office) AS office,
                   any_value(g.yy || lpad(g.num, 5, '0')) AS core,
                   string_agg(DISTINCT raw_name, ' ; ' ORDER BY raw_name) AS names,
                   rare(list_distinct(flatten(list(toks(raw_name))))) AS w
            FROM n LEFT JOIN v_ip USING (instrument_uid) LEFT JOIN v_party USING (party_id)
            GROUP BY n.instrument_uid""")
        con.execute("""CREATE OR REPLACE TEMP TABLE hit AS SELECT DISTINCT p.*, n.ref,
            concat_ws(' v. ', n.creditor, n.debtor) AS case_names, list_has_any(p.w, n.w) AS ok
            FROM pr p JOIN nums n ON n.core = p.core AND list_contains(?, n.court_id)
              AND (p.office = '' OR p.office = n.office)
              AND (n.filed_on IS NULL OR p.recorded_on IS NULL OR n.filed_on <= p.recorded_on)
            """, [courts])  # fmt: skip
        con.execute(f"""INSERT INTO m_printed SELECT CASE WHEN ok THEN 'likely' ELSE 'possible'
            END, '{src}:' || instrument_uid, ref, printed, names, case_names,
            CASE WHEN ok THEN ['case_number', 'a_name_word'] ELSE ['case_number'] END FROM hit""")
        out[src] = dict(zip(
            ("documents_with_a_number", "number_in_a_listed_court", "a_name_agrees"),
            con.execute("""SELECT (SELECT count(*) FROM pr), count(DISTINCT instrument_uid),
                count(DISTINCT instrument_uid) FILTER (ok) FROM hit""").fetchone() or (0, 0, 0),
            strict=True))  # fmt: skip
    return out


KEYS: dict[str, Callable[[Reader, dict[str, Any]], Summary]] = {
    "docket": docket, "two_names": two_names, "ein": ein, "recorded": recorded,
    "printed": printed}  # fmt: skip


def run(keys: Iterable[str], lake: Path, out: Path = OUT, store: Any = None,
        cfg: dict[str, Any] | None = None) -> dict[str, Summary]:  # fmt: skip
    """Run the keys; write <key>.parquet and summary.json under `out`. Returns the summary."""
    cfg = cfg or _load(CONFIG)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "summary.json"
    done: dict[str, Summary] = json.loads(path.read_text()) if path.exists() else {}
    for key in keys:
        con = duckdb.connect()
        con.execute(f"SET temp_directory = '{(out / 'tmp').as_posix()}'")
        if store is not None:
            con.execute("INSTALL httpfs; LOAD httpfs; SET http_retries = 5")
        con.execute(MACROS)
        org_key_macro(con)
        summary = KEYS[key](Reader(con, lake, out / "in", store), cfg)
        summary["grades"] = dict(con.execute(
            f"SELECT grade, count(*) FROM m_{key} GROUP BY 1 ORDER BY 1").fetchall())  # fmt: skip
        con.execute(f"COPY (FROM m_{key} ORDER BY record_a, record_b) "
                    f"TO '{(out / f'{key}.parquet').as_posix()}' (FORMAT parquet)")  # fmt: skip
        con.close()
        done[key] = summary
        path.write_text(json.dumps(done, indent=1, sort_keys=True) + "\n")
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.federal_keys")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="match, measure the controls, write the rows")
    p.add_argument("--key", action="append", choices=sorted(KEYS), help="default: every key")
    p.add_argument("--lake", type=Path, default=Path("data/lake"))
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument(
        "--remote",
        action="store_true",
        help="read sources missing from --lake from storage (only the columns used)",
    )
    args = ap.parse_args(argv)
    store = None
    if args.remote:
        import os

        from equity.lake_sync import DEFAULT_URL, Store

        store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                      key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
    done = run(args.key or list(KEYS), args.lake, args.out, store)
    for key in args.key or list(KEYS):
        print(json.dumps({key: done[key]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
