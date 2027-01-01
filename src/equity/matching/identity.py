"""Which debtor parties are one person: the merge behind people.parquet and person_of.parquet.

A stored party is one name on one record. Two parties are one person or business only on
something the records show:

  same place    the same name at the same street address (street and ZIP, or street, town and
                state; a unit and its building count as one place)
  same record   the same name twice on one judgment or lien, with the same suffix (or none)
  same case     the same name in one court case (its number at its court), with the same
                suffix (or none): a record that lists ANN and ANN JR names two people
  same parcel   the same name on debts that name the same parcel
  same owner    both matched by an automatic rule to the same owner record

A shared name alone, or a name and a ZIP, is not enough: every JOHN SMITH whose record prints no
address used to be one person, who owed all of their debts. They now stay apart and are listed in
same_name.parquet as "same name, not confirmed".

A father and a son share a name and often an address. When one group (an address, a parcel, an
owner) holds two different suffixes (JR and SR), it is cut by suffix there, and a record in it
that prints no suffix joins neither: it could be either one. A company in it stays one company.
When JR and SR are still one person after that, joined through records that print no suffix,
every group of that person holding a suffix is cut the same way. Other groups are left whole.

The rules are exact and give the same answer every run. person_id is the smallest subject of the
group; the merge repeats until no person_id changes.
"""

from __future__ import annotations

import duckdb

MAX_PASSES = 1000  # the merge stops when nothing changes; a run that needs more is an error

SUBJECTS_SQL = """
-- Who a people row is. A debtor party is one subject, except a lien that names several
-- people in one string ("JOHN & MARY DOE"): each of them is a subject of their own, and the
-- lien counts in each one's row (each is liable for it).
CREATE TEMP TABLE subjects AS
WITH split AS (SELECT DISTINCT party_id FROM debtors WHERE name_variant = 'joint')
SELECT DISTINCT party_id || '#' || name_key AS subject, party_id, name_key,
       variant_name AS name
FROM debtors WHERE name_variant = 'joint'
UNION ALL
SELECT DISTINCT party_id, party_id, NULL, NULL FROM debtors
WHERE party_id NOT IN (SELECT party_id FROM split);
-- Every name of a subject that can identify it, with its suffix, place and debt. A party's own
-- name and its aliases name it; each joint name names its own subject; a trust's settlor is
-- someone else and merges nothing.
CREATE TEMP TABLE subject_name AS
SELECT DISTINCT s.subject, d.party_id, d.instrument_uid,
       CASE WHEN d.party_kind = 'org' AND coalesce(d.org_name_norm, '') <> ''
            THEN 'org:' || d.org_name_norm
            WHEN d.party_kind <> 'org' AND name_words(d.name_key) >= 2
            THEN 'person:' || d.name_key END AS who,
       CASE WHEN d.party_kind = 'org' THEN '' ELSE coalesce(d.suffix_key, '') END AS suffix,
       d.addr_key, t.town_key
FROM debtors d JOIN subjects s ON s.party_id = d.party_id
LEFT JOIN party_town t ON t.party_id = d.party_id
WHERE (s.name_key IS NULL AND coalesce(d.name_variant, 'alias') = 'alias')
   OR (s.name_key = d.name_key AND d.name_variant = 'joint');
-- The subject a match belongs to: one joint name's match is that person's; any other match
-- of a split party (the whole string, an address) belongs to every name on it.
CREATE TEMP TABLE match_subject AS
SELECT DISTINCT s.subject, m.debtor_party_id, m.instrument_uid, m.owner_party_id,
       m.parcel_uid, m.decision, m.owner_name_variant, m.debtor_name_variant
FROM matches m JOIN subjects s ON s.party_id = m.debtor_party_id
WHERE s.name_key IS NULL OR m.debtor_name_variant IS DISTINCT FROM 'joint'
   OR s.name_key = m.key;
CREATE TEMP TABLE person_groups AS
-- The debtor side of a lien on a parcel is its owner of the day, by parcel.
SELECT DISTINCT subject, party_id AS grp FROM subject_name WHERE starts_with(party_id, 'owner-of:')
UNION
SELECT subject, who || '|' || addr_key FROM subject_name
WHERE who IS NOT NULL AND addr_key IS NOT NULL
UNION
SELECT subject, who || '|town|' || town_key FROM subject_name
WHERE who IS NOT NULL AND town_key IS NOT NULL
UNION
-- One record or case that lists the name with JR and without it names two people.
SELECT subject, who || '|record|' || instrument_uid || '|' || suffix FROM subject_name
WHERE who IS NOT NULL AND instrument_uid IS NOT NULL
UNION
SELECT n.subject, n.who || '|case|' || c.case_key || '|' || n.suffix
FROM subject_name n JOIN debt_case c USING (instrument_uid) WHERE n.who IS NOT NULL
UNION
SELECT n.subject, n.who || '|parcel|' || l.parcel_uid
FROM subject_name n JOIN d_lot l USING (instrument_uid)
WHERE n.who IS NOT NULL AND l.parcel_uid IS NOT NULL
UNION
SELECT DISTINCT subject, 'owner:' || owner_party_id FROM match_subject
WHERE decision = 'auto' AND owner_party_id IS NOT NULL
  -- Two people who matched one joint owner string ("SMITH JOHN & JANE") are two people,
  -- and a split party's whole-string match is every name's, so it merges no one.
  AND coalesce(owner_name_variant, 'alias') = 'alias'
  AND coalesce(debtor_name_variant, 'alias') IN ('alias', 'joint')
  AND (debtor_name_variant = 'joint'
       OR debtor_party_id NOT IN (SELECT party_id FROM subjects WHERE name_key IS NOT NULL));
-- A person's liens at "12 MAIN ST APT 3" and at "12 MAIN ST" (same name) are one person:
-- the unit row also takes the building row's group, when there is one.
INSERT INTO person_groups
SELECT DISTINCT n.subject, n.who || '|' || b.base_key
FROM subject_name n JOIN addr_base b ON b.addr_key = n.addr_key AND b.base_key <> n.addr_key
WHERE starts_with(n.who, 'person:')
  AND n.who || '|' || b.base_key IN (SELECT grp FROM person_groups);
-- A subject's suffix ('' when its record prints none, or prints two different ones).
CREATE TEMP TABLE subject_suffix AS
SELECT subject, CASE WHEN count(DISTINCT suffix) = 1 THEN min(suffix) ELSE '' END AS suffix
FROM (SELECT DISTINCT subject, suffix FROM subject_name WHERE suffix <> '') GROUP BY subject;
-- Each group's members with their suffix, and whether the member is a company (no person name).
CREATE TEMP TABLE group_member AS
WITH company AS (
    SELECT subject FROM subject_name GROUP BY subject
    HAVING bool_or(starts_with(who, 'org:')) AND NOT bool_or(starts_with(who, 'person:')))
SELECT g.subject, g.grp, coalesce(x.suffix, '') AS suffix, c.subject IS NOT NULL AS company
FROM person_groups g LEFT JOIN subject_suffix x USING (subject)
LEFT JOIN company c USING (subject);
-- The groups to cut by suffix: first those that hold two different suffixes themselves.
CREATE TEMP TABLE cut_group AS
SELECT grp FROM group_member WHERE suffix <> '' GROUP BY grp HAVING count(DISTINCT suffix) > 1;
"""
# A debtor's street, town and state, for the records that give no ZIP (or a mistyped one). The
# state is part of it: 100 MAIN ST, SPRINGFIELD is an address in several states.
TOWNS_SQL = """
CREATE TEMP TABLE party_town AS
SELECT DISTINCT p.party_id,
       street_norm(a.line1) || '|' || upper(trim(a.city)) || '|' || upper(trim(a.state)) AS town_key
FROM ({parties}) p JOIN addr_all a USING (address_id)
WHERE street_norm(a.line1) <> '' AND trim(a.city) <> '' AND trim(a.state) <> ''
  AND p.party_id IN (SELECT party_id FROM debtors);
"""
# The court case behind each debt: the case itself, and its number at its court, so one case held
# by two sources is one case.
NO_CASES_SQL = "CREATE TEMP TABLE debt_case (instrument_uid VARCHAR, case_key VARCHAR)"
COURT_CASES_SQL = """
INSERT INTO debt_case
SELECT DISTINCT judgment_uid, case_uid FROM c_judg WHERE case_uid IS NOT NULL
UNION
SELECT DISTINCT j.judgment_uid, c.court_id || '|' || c.case_number_norm
FROM c_judg j JOIN c_case_raw c ON c.case_uid = j.case_uid
WHERE coalesce(c.court_id, '') <> '' AND coalesce(c.case_number_norm, '') <> '';
"""
WRIT_CASES_SQL = """
INSERT INTO debt_case SELECT DISTINCT 'writ:' || case_uid, case_uid FROM w_cp
WHERE 'writ:' || case_uid IN (SELECT instrument_uid FROM debtors);
"""
# Each group is a star around its smallest subject, both ways, so the edges grow with the
# subjects, not with the square of a group.
EDGES_SQL = """
CREATE OR REPLACE TEMP TABLE person_edges AS
WITH hub AS (SELECT grp, min(subject) AS h FROM person_groups GROUP BY grp)
SELECT DISTINCT * FROM (
    SELECT g.subject AS x, hub.h AS y FROM person_groups g JOIN hub USING (grp)
    UNION ALL
    SELECT hub.h, g.subject FROM person_groups g JOIN hub USING (grp)
    UNION ALL
    SELECT subject, subject FROM subjects);
CREATE OR REPLACE TEMP TABLE subject_of AS
SELECT x AS subject, min(y) AS person_id FROM person_edges GROUP BY x;
"""
# One pass: each subject takes the smallest person_id of its neighbours, then that person_id's own
# (a shortcut along the chain). Both are subjects of the same person, so the result is too.
MERGE_STEP_SQL = """
CREATE OR REPLACE TEMP TABLE subject_prev AS SELECT * FROM subject_of;
CREATE OR REPLACE TEMP TABLE subject_of AS
WITH step AS (
    SELECT e.x AS subject, min(p.person_id) AS person_id
    FROM person_edges e JOIN subject_prev p ON p.subject = e.y GROUP BY e.x)
SELECT s.subject, j.person_id FROM step s JOIN step j ON j.subject = s.person_id;
"""
CHANGED_SQL = """
SELECT count(*) FROM subject_of s JOIN subject_prev p USING (subject)
WHERE s.person_id <> p.person_id
"""
# Merged people who still carry two different suffixes (a JR and a SR joined through records that
# print neither): cut every group of theirs that holds a suffix.
CLASH_CUT_SQL = """
INSERT INTO cut_group
WITH clash AS (
    SELECT so.person_id FROM subject_of so JOIN subject_suffix x USING (subject)
    GROUP BY so.person_id HAVING count(DISTINCT x.suffix) > 1)
SELECT DISTINCT m.grp FROM group_member m JOIN subject_of so USING (subject)
WHERE m.suffix <> '' AND so.person_id IN (SELECT person_id FROM clash)
  AND m.grp NOT IN (SELECT grp FROM cut_group);
"""
# Cut a group by suffix: each suffix keeps its own part, the companies keep theirs, and a person
# with no suffix leaves the group (it could be either one).
SPLIT_SQL = """
CREATE OR REPLACE TEMP TABLE person_groups AS
SELECT subject, grp || CASE WHEN grp NOT IN (SELECT grp FROM cut_group) THEN ''
                            WHEN suffix <> '' THEN '|' || suffix ELSE '|company' END AS grp
FROM group_member
WHERE suffix <> '' OR company OR grp NOT IN (SELECT grp FROM cut_group);
"""
# People the run keeps apart although they share a full name, where the record gives no street
# address or the suffixes differ. Two people of one name at two addresses are not listed: that is
# what a common name looks like.
SAME_NAME_SQL = """
CREATE TEMP TABLE same_name AS
WITH who AS (
    SELECT n.who, so.person_id,
           bool_or(n.addr_key IS NOT NULL OR n.town_key IS NOT NULL) AS has_address,
           max(x.suffix) AS suffix
    FROM subject_name n JOIN subject_of so USING (subject)
    LEFT JOIN subject_suffix x USING (subject)
    WHERE n.who IS NOT NULL AND NOT starts_with(n.party_id, 'owner-of:') GROUP BY ALL
), clash AS (
    SELECT DISTINCT n.who FROM subject_name n JOIN split_subject USING (subject)
), named AS (
    SELECT who, count(*) AS people, bool_or(NOT has_address) AS missing FROM who GROUP BY who
    HAVING count(*) > 1)
SELECT split_part(w.who, ':', 1) AS kind, substr(w.who, strpos(w.who, ':') + 1) AS name_key,
       w.person_id, w.suffix, w.has_address, named.people AS people_with_name,
       'same name, not confirmed' AS status,
       CASE WHEN NOT w.has_address THEN 'this record gives no street address'
            WHEN w.who IN (SELECT who FROM clash)
            THEN 'records of the name print different suffixes'
            ELSE 'another record of the name gives no street address' END AS reason
FROM who w JOIN named USING (who)
WHERE named.missing OR w.who IN (SELECT who FROM clash);
"""
WORK_TABLES = ("subject_name", "subject_suffix", "debt_case", "party_town", "person_groups",
               "person_edges", "group_member", "cut_group", "split_subject",
               "subject_prev")  # fmt: skip


def _has(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]
    ).fetchone()
    return bool(row and row[0])


def _count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    row = con.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608 (our own table)
    return int(row[0]) if row else 0


def _spread(con: duckdb.DuckDBPyConnection) -> None:
    """Give every subject the smallest subject it is connected to: repeat the pass until no
    person_id changes, and fail rather than stop short."""
    con.execute(EDGES_SQL)
    for _ in range(MAX_PASSES):
        con.execute(MERGE_STEP_SQL)
        row = con.execute(CHANGED_SQL).fetchone()
        if not (row and row[0]):
            return
    raise RuntimeError(f"identity merge did not settle in {MAX_PASSES} passes")


def merge(con: duckdb.DuckDBPyConnection) -> None:
    """Build subjects, match_subject, subject_of (subject -> person_id) and same_name from
    `debtors`, `matches`, `d_lot` and the court views when the run has them."""
    con.execute(NO_CASES_SQL)
    if _has(con, "c_judg") and _has(con, "c_case_raw"):
        con.execute(COURT_CASES_SQL)
    if _has(con, "w_cp"):
        con.execute(WRIT_CASES_SQL)
    parties = " UNION ALL ".join(
        f"SELECT party_id, address_id FROM {view}"  # noqa: S608 (our own view names)
        for view in ("d_party", "c_party", "w_party")
        if _has(con, view)
    )
    con.execute(TOWNS_SQL.format(parties=parties))
    con.execute(SUBJECTS_SQL)
    # Cut the groups that hold two suffixes, merge; then cut every suffix group of a person who
    # still holds two, and merge again. After the second cut a suffix reaches only its own
    # suffix, so no person holds two.
    con.execute(SPLIT_SQL)
    _spread(con)
    cut = _count(con, "cut_group")
    con.execute(CLASH_CUT_SQL)
    if _count(con, "cut_group") > cut:
        con.execute(SPLIT_SQL)
        _spread(con)
    con.execute(
        "CREATE TEMP TABLE split_subject AS SELECT DISTINCT subject FROM group_member"
        " WHERE grp IN (SELECT grp FROM cut_group)"
    )
    con.execute(SAME_NAME_SQL)
    for table in WORK_TABLES:
        con.execute(f"DROP TABLE {table}")
