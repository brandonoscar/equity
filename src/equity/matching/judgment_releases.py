"""Tie satisfactions that cite nothing to the recorded judgments they pay (exact rules, no AI).

Some clerks (Duval, Santa Rosa and Brevard FL among them) index every satisfaction without
naming the document it satisfies, and print it as a bare "SATISFACTION" or "RELEASE", so even
whether it pays a judgment, a mortgage or a tax lien is not written down. This module applies
the idea of equity.matching.release_links to judgments: a satisfaction closes a judgment only
when the records leave no other reading.

A satisfaction S may pay a judgment J (a candidate pair) when all of these hold:

  - S and J are in the same county's records (one source: jr_docs.source_id; a missing source
    reads as one unnamed source, so it never pairs with a named one);
  - J was recorded on or before S;
  - they share a debtor (the same name_key, a key of at least two words): a judgment's
    debtor, a satisfaction's debtor or borrower, whose generational suffixes do not conflict
    (JR and SR, II and III: name_key drops them, jr_names.sfx keeps them);
  - S's releasing party (its creditor or lender names) is J's creditor, or the assignee of a
    recorded assignment that cites J;
  - neither is already tied by a citation (a satisfaction that cites anything, and a judgment
    a satisfaction cites, take no part), J is not already printed as satisfied, and S's own
    wording does not name a mortgage, deed of trust, tax lien (or STATE TAX), mechanic's lien,
    lis pendens or tax certificate (delinquency), nor read as a termination or a PARTIAL
    satisfaction, which leaves the judgment open (OTHER_WORDING).

One satisfaction closes one judgment, and one judgment is closed by at most one. Pairings are
resolved as release_links does: a judgment is called paid only when every pairing that ties the
most satisfactions needs it, and the satisfaction is named only when every such pairing uses
the same one. No tie is broken by date. Those pairings are taken over the satisfactions with at
least one creditor or assignee tie only: a satisfaction whose every tie is doubt or other_lien
stays in the group (its judgments still read one_of_n) but is never assumed to pay one, so it
cannot push another satisfaction onto a second judgment.

Two kinds of tie never close a judgment, though they keep the answer open:

  - doubt: the releasing party shares only a distinctive word with the creditor (a spelling
    variant, a shortened name), or one side names no creditor;
  - other_lien: the satisfaction could as well pay another lien (a mortgage, deed of trust,
    tax, mechanic's, HOA or statutory lien, a modification, financing statement or contract for
    deed: OTHER_LIENS). Its wording names no judgment, and
    such a lien recorded on or before it, in the same records, has one of its debtors as
    debtor and its releasing party as creditor. So does a paper the index does not describe
    (OTHER_PAPERS) between them, recorded after the earliest judgment the satisfaction could
    pay or worded as a judgment. A satisfaction like that stays unclear.

Statuses (jr_link.status):
  paid_parties  every reading needs this judgment paid; release_uid set when one satisfaction
                pays it in every reading. Only on a source whose rule scored at least 97% on
                the hidden-citation test (docs/judgment_releases.md); else maybe_paid
  maybe_paid    as paid_parties, where the test did not reach 97%
  one_of_n      one or more of the group's N candidate judgments are paid; which is unknown
  unclear       its only candidates are satisfactions that could pay another lien instead

Inputs, as tables on the connection:
  jr_docs(instrument_uid, doc_type, recorded_on, raw[, source_id])
                                        doc_type JUDGMENT, RELEASE, LIEN or PAPER
  jr_names(instrument_uid, role, k[, sfx])  role debtor or creditor; k a name_key of 2+ words;
                                        sfx the name's suffix_key ('' when none)
  jr_assignee(judgment_uid, k)          assignee name keys of assignments that cite it
  jr_cited(from_uid, to_uid)            citations from satisfactions (either side is settled)

Output: jr_link(judgment_uid, status, release_uid, basis, candidates, releases).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import duckdb

from equity.matching import release_links

# Recorded judgment documents this rule closes (schema doc types).
JUDGMENT_TYPES = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT")
# Other liens a satisfaction could pay instead of a judgment (schema doc types), and wording that
# says a satisfaction pays one of them. Lubbock TX prints RELEASE FTL and RELEASE STATE TAX LIEN.
OTHER_LIENS = (
    "MORTGAGE",
    "DEED_OF_TRUST",
    "TAX_LIEN_FEDERAL",
    "TAX_LIEN_STATE",
    "MECHANICS_LIEN",
    "HOA_LIEN",
    "STATUTORY_LIEN",
    "MODIFICATION",
    "FIXTURE_FILING",
    "LAND_CONTRACT",
)
# Papers whose index says nothing of what they are (OTHER: Santa Rosa FL's COURT PAPER, Brevard's
# JUDGMENT REAL PROPERTY): one of the same debtor and creditor, recorded on or before the
# satisfaction and after the judgment (a lawsuit's earlier papers are not paid), or whose wording
# says judgment, may be what it pays.
OTHER_PAPERS = ("OTHER",)
# PARTIAL (and the whole words PART, PT, PTL, PARTL, PRTL, as in SATISFACTION IN PART): a
# partial satisfaction leaves the judgment open; PARTY and APARTMENT do not match. STATE TAX:
# WV prints "STATE TAX PARTIAL RELEASE" and "STATE TAX RELEASE" with no LIEN.
OTHER_WORDING = (
    r"MORTG|MTG|DEED OF TRUST|TAX LIEN|\bFTL\b|\bSTL\b|MECHANIC|TERMINAT|LIS PENDENS|DELINQUEN"
    r"|PARTIAL|\b(PART|PT|PTL|PARTL|PRTL)\b|STATE TAX"
)
# Generational suffixes, as the matcher's suffix_key reads them (equity.matching.resolve).
SUFFIXES = ("JR", "SR", "II", "III", "IV", "V", "2ND", "3RD")


def suffix_sql(n: str) -> str:
    """SQL for the matcher's suffix_key of the name expression n ('' when none)."""
    sx = ", ".join(f"'{x}'" for x in SUFFIXES)
    return (
        "array_to_string(list_sort(list_distinct(list_filter(string_split(trim(regexp_replace("
        f"upper(coalesce({n}, '')), '[^A-Z0-9]+', ' ', 'g')), ' '), lambda w: w IN ({sx})))), ' ')"
    )


# Roles naming each side, as sources print them on judgments, satisfactions and other liens.
DEBTOR_ROLES = ("debtor", "borrower", "defendant", "grantor")
CREDITOR_ROLES = ("creditor", "lender", "plaintiff", "grantee")

# The hidden-citation test's result decides the paid label (docs/judgment_releases.md):
# 'paid_parties' once at least 97% of judgments called paid are right, else 'maybe_paid'.
# 2026-12-28: Lubbock and Tom Green TX 653 of 654 scored right (99.8%), Okeechobee FL 108 of
# 110 (98.2%); about the same with every satisfaction's citation hidden.
PAID_STATUS = "paid_parties"

BASIS = {1: "creditor", 2: "assignee", 4: "doubt", 6: "other_lien"}

_GENERIC = (
    *release_links.GENERIC,
    "LAW",
    "OFFICE",
    "OFFICES",
    "PA",
    "PC",
    "PLLC",
    "ATTORNEY",
    "ATTORNEYS",
    "STATE",
    "COUNTY",
    "CITY",
    "DEPARTMENT",
    "REVENUE",
    "COLLECTION",
    "COLLECTIONS",
    "RECOVERY",
    "ACCEPTANCE",
    "PORTFOLIO",
    "ASSET",
    "ASSETS",
    "ONE",
)

CANDIDATES_SQL = f"""
CREATE OR REPLACE TEMP TABLE jr_pair AS
WITH sat AS (
    SELECT * FROM jr_docs WHERE doc_type = 'RELEASE'
      AND instrument_uid NOT IN (SELECT from_uid FROM jr_cited)
      AND NOT regexp_matches(upper(coalesce(raw, '')), '{OTHER_WORDING}')),
jud AS (
    SELECT * FROM jr_docs WHERE doc_type = 'JUDGMENT'
      AND instrument_uid NOT IN (SELECT to_uid FROM jr_cited)
      AND upper(coalesce(raw, '')) NOT LIKE '%(SATISFIED)'),
holder AS (
    SELECT instrument_uid AS judgment_uid, k, 'creditor' AS basis FROM jr_names
    WHERE role = 'creditor' AND instrument_uid IN (SELECT instrument_uid FROM jud)
    UNION
    SELECT judgment_uid, k, 'assignee' FROM jr_assignee),
-- a shared debtor: an equi-join on the judgments' own debtor keys (judgments are few)
jd AS (SELECT n.instrument_uid AS judgment_uid, n.k, n.sfx, j.recorded_on, j.source_id
       FROM jr_names n JOIN jud j USING (instrument_uid) WHERE n.role = 'debtor'),
sd AS (SELECT n.instrument_uid AS release_uid, n.k, n.sfx, s.recorded_on, s.raw, s.source_id
       FROM jr_names n JOIN sat s USING (instrument_uid) WHERE n.role = 'debtor'),
-- one county's records; suffixes that differ (JR and SR) are two people
pair AS (
    SELECT DISTINCT sd.release_uid, jd.judgment_uid, sd.raw
    FROM jd JOIN sd ON sd.k = jd.k AND jd.recorded_on <= sd.recorded_on
     AND sd.source_id IS NOT DISTINCT FROM jd.source_id
     AND NOT (sd.sfx <> '' AND jd.sfx <> '' AND sd.sfx <> jd.sfx)),
rk AS (SELECT instrument_uid AS release_uid, k FROM jr_names WHERE role = 'creditor'
       AND instrument_uid IN (SELECT release_uid FROM pair)),
tie AS (
    SELECT p.release_uid, p.judgment_uid,
        min(CASE
            WHEN h.k = rk.k AND h.basis = 'creditor' THEN 1
            WHEN h.k = rk.k THEN 2
            WHEN len(list_filter(list_intersect(string_split(rk.k, ' '), string_split(h.k, ' ')),
                                 lambda w: w NOT IN {_GENERIC})) > 0 THEN 4
            ELSE 9 END) AS tie
    FROM pair p JOIN rk USING (release_uid) JOIN holder h USING (judgment_uid)
    GROUP BY ALL),
-- satisfactions that could pay another lien instead: no judgment in their wording, and such a
-- lien on or before them with one of their debtors as debtor and their releasing party as creditor
first_jud AS (SELECT p.release_uid, min(j.recorded_on) AS on_ FROM pair p
              JOIN jud j ON j.instrument_uid = p.judgment_uid GROUP BY 1),
mtg AS (SELECT * FROM jr_docs WHERE doc_type IN ('LIEN', 'PAPER')
        AND instrument_uid NOT IN (SELECT to_uid FROM jr_cited)),
could_other AS (
    SELECT DISTINCT sd.release_uid
    FROM (SELECT * FROM sd WHERE release_uid IN (SELECT release_uid FROM pair)
            AND NOT regexp_matches(upper(coalesce(raw, '')), 'JUDG')) sd
    JOIN jr_names mb ON mb.k = sd.k AND mb.role = 'debtor'
    JOIN mtg m ON m.instrument_uid = mb.instrument_uid AND m.recorded_on <= sd.recorded_on
     AND m.source_id IS NOT DISTINCT FROM sd.source_id
    JOIN jr_names ml ON ml.instrument_uid = m.instrument_uid AND ml.role = 'creditor'
    JOIN rk ON rk.release_uid = sd.release_uid AND rk.k = ml.k
    JOIN first_jud f ON f.release_uid = sd.release_uid
    WHERE m.doc_type = 'LIEN' OR m.recorded_on > f.on_
       OR regexp_matches(upper(coalesce(m.raw, '')), 'JUDG'))
-- tie 1 creditor, 2 assignee: the satisfaction may close it. 4 (doubt) and 6 (it could pay
-- another lien): a possible answer that never closes it, as is a pair where either side names no
-- creditor. 9: the creditor names differ; not a candidate.
SELECT release_uid, judgment_uid, tie FROM (
    SELECT p.release_uid, p.judgment_uid,
           CASE WHEN coalesce(t.tie, 4) < 9
                     AND p.release_uid IN (SELECT release_uid FROM could_other)
                THEN 6 ELSE coalesce(t.tie, 4) END AS tie
    FROM pair p LEFT JOIN tie t USING (release_uid, judgment_uid))
WHERE tie < 9
"""  # noqa: S608 - only fixed word lists are interpolated


def resolve(
    pairs: Iterable[tuple[str, str, int]], paid: str = PAID_STATUS
) -> list[tuple[str, str, str | None, str, int, int]]:
    """Rows (judgment_uid, status, release_uid, basis, candidates, releases) from candidate
    pairs (release_uid, judgment_uid, tie), resolved as release_links resolves mortgages.

    The pairings that decide paid are taken over satisfactions with at least one tie of 3 or
    less: one whose ties are all doubt or other_lien never closes a judgment, so it must not be
    assumed to pay one either (that would force a creditor's satisfaction onto a second
    judgment). It stays in the group: candidates, releases and the basis of an unpaid judgment
    come from every pair."""
    pairs = list(pairs)
    strong = {r for r, _, t in pairs if t <= 3}
    # groups (joined by pairs) holding a satisfaction with no tie of 3 or less: only there do
    # the pairings over strong satisfactions differ from those over all, so only there are
    # they run a second time
    root: dict[str, str] = {}

    def find(x: str) -> str:
        while root.setdefault(x, x) != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    for rel, jud, _ in pairs:
        root[find("r" + rel)] = find("j" + jud)
    weak = {find("r" + rel) for rel, _, _ in pairs if rel not in strong}
    full = release_links.resolve(pairs, BASIS)
    again = [p for p in pairs if p[0] in strong and find("j" + p[1]) in weak]
    decided = {row[0]: row for row in full if find("j" + row[0]) not in weak}
    decided.update({row[0]: row for row in release_links.resolve(again, BASIS)} if again else {})
    out = []
    for j, status, release, basis, n, r in full:
        if j in decided and decided[j][1] == "released_parties":
            status, release, basis = paid, decided[j][2], decided[j][3]
        elif basis == "other_lien":
            status, release = "unclear", None
        else:
            status, release = "one_of_n", None
        out.append((j, status, release, basis, n, r))
    return out


def link(con: duckdb.DuckDBPyConnection, paid: str = PAID_STATUS) -> None:
    """Build jr_pair and jr_link from the jr_* input tables."""
    for table, col, kind in (("jr_docs", "source_id", "VARCHAR"), ("jr_names", "sfx", "VARCHAR")):
        have = {r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()}
        if col not in have:  # one unnamed source; names without suffixes
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
    con.execute("UPDATE jr_names SET sfx = '' WHERE sfx IS NULL")
    con.execute(CANDIDATES_SQL)
    rows = resolve(
        con.execute("SELECT release_uid, judgment_uid, tie FROM jr_pair ORDER BY ALL").fetchall(),
        paid,
    )
    con.execute("""CREATE OR REPLACE TEMP TABLE jr_link (judgment_uid VARCHAR, status VARCHAR,
                   release_uid VARCHAR, basis VARCHAR, candidates INTEGER, releases INTEGER)""")
    if rows:
        con.executemany("INSERT INTO jr_link VALUES (?, ?, ?, ?, ?, ?)", rows)


def build_inputs(
    con: duckdb.DuckDBPyConnection,
    inst: str,
    ip: str,
    party: str,
    ref: str,
    judgments: str = "true",
) -> None:
    """The jr_* inputs from tables or views shaped like the lake's instrument(instrument_uid,
    doc_type, doc_type_raw, recorded_on[, source_id]), instrument_party(instrument_uid, party_id,
    role), party(party_id, raw_name) and instrument_ref(from_uid, to_uid, ref_type). judgments:
    a SQL predicate on instrument_uid choosing the judgments to settle. It picks debtor names
    only: every recorded judgment naming one of those judgments' debtors is read as well (a
    competitor for the same satisfactions), and so are satisfactions and other liens with such a
    debtor-side name, so a whole state's records stay a small join."""
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {inst}").fetchall()}  # noqa: S608
    src = "source_id" if "source_id" in have else "NULL::VARCHAR"
    jt = ", ".join(f"'{x}'" for x in JUDGMENT_TYPES)
    dr = ", ".join(f"'{x}'" for x in DEBTOR_ROLES)
    cr = ", ".join(f"'{x}'" for x in CREDITOR_ROLES)
    ol = ", ".join(f"'{x}'" for x in OTHER_LIENS)
    op = ", ".join(f"'{x}'" for x in OTHER_PAPERS)
    con.execute(f"""
CREATE OR REPLACE TEMP TABLE jr_docs AS
SELECT instrument_uid,
       CASE WHEN doc_type IN ({jt}) THEN 'JUDGMENT'
            WHEN doc_type = 'RELEASE' THEN 'RELEASE'
            WHEN doc_type IN ({op}) THEN 'PAPER' ELSE 'LIEN' END AS doc_type,
       recorded_on, doc_type_raw AS raw, {src} AS source_id,
       doc_type IN ({jt}) AND coalesce({judgments}, false) AS chosen
FROM {inst}
WHERE recorded_on IS NOT NULL AND doc_type IN ({jt}, 'RELEASE', {ol}, {op});
CREATE OR REPLACE TEMP TABLE jr_all_names AS
SELECT DISTINCT ip.instrument_uid,
       CASE WHEN ip.role IN ({dr}) THEN 'debtor' ELSE 'creditor' END AS role,
       name_key(p.raw_name) AS k, {suffix_sql("p.raw_name")} AS sfx
FROM {ip} ip JOIN {party} p USING (party_id)
JOIN jr_docs d USING (instrument_uid)
WHERE ip.role IN ({dr}, {cr}) AND name_words(name_key(p.raw_name)) >= 2;
-- the chosen judgments' debtors; only documents naming one of them as debtor are kept (other
-- judgments too: they compete for the same satisfactions)
CREATE OR REPLACE TEMP TABLE jr_keys AS
SELECT DISTINCT n.k FROM jr_all_names n JOIN jr_docs d USING (instrument_uid)
WHERE d.chosen AND n.role = 'debtor';
""")  # noqa: S608 - fixed role and type lists, and the caller's table names
    # The co-debtors on those judgments and on satisfactions naming one of them, until none is
    # new: a satisfaction naming a chosen debtor and a co-debtor may pay the co-debtor's
    # judgment instead, so the filtered run reads the same groups as a run over every judgment.
    while True:
        con.execute("""
CREATE OR REPLACE TEMP TABLE jr_new_keys AS
SELECT DISTINCT n2.k FROM jr_all_names n1
JOIN jr_docs d ON d.instrument_uid = n1.instrument_uid AND d.doc_type IN ('JUDGMENT', 'RELEASE')
JOIN jr_all_names n2 ON n2.instrument_uid = n1.instrument_uid AND n2.role = 'debtor'
WHERE n1.role = 'debtor' AND n1.k IN (SELECT k FROM jr_keys)
  AND n2.k NOT IN (SELECT k FROM jr_keys)""")
        row = con.execute("SELECT count(*) FROM jr_new_keys").fetchone()
        if not row or not row[0]:
            break
        con.execute("INSERT INTO jr_keys SELECT k FROM jr_new_keys")
    con.execute("DROP TABLE jr_new_keys")
    con.execute(f"""
CREATE OR REPLACE TEMP TABLE jr_names AS
SELECT n.* FROM jr_all_names n
WHERE n.instrument_uid IN (SELECT instrument_uid FROM jr_docs WHERE chosen)
   OR n.instrument_uid IN (SELECT a.instrument_uid FROM jr_all_names a
                           WHERE a.role = 'debtor' AND a.k IN (SELECT k FROM jr_keys));
CREATE OR REPLACE TEMP TABLE jr_rel_all AS
SELECT instrument_uid FROM jr_docs WHERE doc_type = 'RELEASE';
DELETE FROM jr_docs WHERE NOT chosen
  AND instrument_uid NOT IN (SELECT instrument_uid FROM jr_names);
ALTER TABLE jr_docs DROP COLUMN chosen;
DROP TABLE jr_all_names;
DROP TABLE jr_keys;
CREATE OR REPLACE TEMP TABLE jr_ref AS
SELECT from_uid, to_uid, ref_type FROM {ref}
WHERE from_uid IN (SELECT instrument_uid FROM jr_docs)
   OR to_uid IN (SELECT instrument_uid FROM jr_docs);
-- a satisfaction's citation settles both sides even when the satisfaction names nobody usable
CREATE OR REPLACE TEMP TABLE jr_cited AS
SELECT DISTINCT from_uid, to_uid FROM jr_ref
WHERE from_uid IN (SELECT instrument_uid FROM jr_rel_all);
DROP TABLE jr_rel_all;
CREATE OR REPLACE TEMP TABLE jr_assignee AS
SELECT DISTINCT r.to_uid AS judgment_uid, name_key(p.raw_name) AS k
FROM jr_ref r JOIN jr_docs j ON j.instrument_uid = r.to_uid AND j.doc_type = 'JUDGMENT'
JOIN {ip} ip ON ip.instrument_uid = r.from_uid AND ip.role = 'assignee'
JOIN {party} p USING (party_id)
WHERE r.ref_type = 'assigns' AND name_words(name_key(p.raw_name)) >= 2;
""")  # noqa: S608 - fixed role and type lists, and the caller's table names


def inputs_from_lake(con: duckdb.DuckDBPyConnection, lake: str, sources: list[str]) -> None:
    """build_inputs from sources' lake tables (<lake>/<source_id>/<table>/*.parquet), current
    rows only; ids are prefixed with the source id."""

    from pathlib import Path

    def t(table: str) -> str:
        have = [s for s in sources if any(Path(lake, s, table).glob("*.parquet"))]
        if not have:  # a source that stores no citations at all (Duval, Santa Rosa, Brevard FL)
            return (
                "(SELECT NULL::VARCHAR AS source_id, NULL::VARCHAR AS from_uid, NULL::VARCHAR "
                "AS to_uid, NULL::VARCHAR AS ref_type, NULL::TIMESTAMP AS superseded_at "
                "WHERE false)"
            )
        globs = ", ".join(f"'{lake}/{s}/{table}/*.parquet'" for s in have)
        return f"read_parquet([{globs}], union_by_name = true)"

    con.execute(f"""
CREATE OR REPLACE TEMP VIEW jr_v_inst AS
SELECT source_id || ':' || instrument_uid AS instrument_uid, doc_type, doc_type_raw, recorded_on,
       source_id
FROM {t("instrument")} WHERE superseded_at IS NULL;
CREATE OR REPLACE TEMP VIEW jr_v_ip AS
SELECT source_id || ':' || instrument_uid AS instrument_uid, source_id || ':' || party_id
       AS party_id, role
FROM {t("instrument_party")} WHERE superseded_at IS NULL;
CREATE OR REPLACE TEMP VIEW jr_v_party AS
SELECT source_id || ':' || party_id AS party_id, raw_name
FROM {t("party")} WHERE superseded_at IS NULL;
CREATE OR REPLACE TEMP VIEW jr_v_ref AS
SELECT source_id || ':' || from_uid AS from_uid, source_id || ':' || to_uid AS to_uid, ref_type
FROM {t("instrument_ref")} WHERE superseded_at IS NULL;
""")  # noqa: S608 - the caller's paths
    build_inputs(con, "jr_v_inst", "jr_v_ip", "jr_v_party", "jr_v_ref")


def for_records(
    docs: list[tuple[str, str, Any, str | None]] | list[tuple[str, str, Any, str | None, str]],
    names: list[tuple[str, str, str]],
    assignees: list[tuple[str, str]],
    cited: list[tuple[str, str]],
) -> dict[str, tuple[str, str | None, str, int, int]]:
    """link() on one debtor's records, from printed names: docs as (uid, doc_type JUDGMENT,
    RELEASE, LIEN (OTHER_LIENS) or PAPER (OTHER_PAPERS), recorded_on, raw wording[, source_id]:
    without it every doc reads as one source); names as (uid,
    role debtor or creditor, raw name); assignees as (judgment uid, raw name); cited as (from
    uid, to uid) citations from satisfactions. Returns {judgment uid: (status, release_uid,
    basis, candidates, releases)}."""
    con = release_links.connect()
    con.execute(
        "CREATE TABLE jr_docs (instrument_uid VARCHAR, doc_type VARCHAR, recorded_on DATE, "
        "raw VARCHAR, source_id VARCHAR)"
    )
    con.execute("CREATE TABLE raw_names (instrument_uid VARCHAR, role VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE raw_assignee (judgment_uid VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE jr_cited (from_uid VARCHAR, to_uid VARCHAR)")
    rows = [(*d[:4], d[4] if len(d) > 4 else None) for d in docs if d[2] is not None]
    for table, data, marks in (
        ("jr_docs", rows, 5),
        ("raw_names", names, 3),
        ("raw_assignee", assignees, 2),
        ("jr_cited", cited, 2),
    ):
        if data:
            sql = f"INSERT INTO {table} VALUES ({', '.join('?' * marks)})"  # noqa: S608 - fixed names
            con.executemany(sql, data)
    con.execute(f"""
        CREATE TABLE jr_names AS SELECT DISTINCT instrument_uid, role, name_key(n) AS k,
               {suffix_sql("n")} AS sfx
        FROM raw_names WHERE name_words(name_key(n)) >= 2;
        CREATE TABLE jr_assignee AS SELECT DISTINCT judgment_uid, name_key(n) AS k
        FROM raw_assignee WHERE name_words(name_key(n)) >= 2;""")  # noqa: S608 - fixed SQL
    link(con)
    return {str(r[0]): (str(r[1]), r[2], str(r[3]), int(r[4]), int(r[5]))
            for r in con.execute("SELECT * FROM jr_link").fetchall()}  # fmt: skip


# The hidden-citation test: satisfactions that cite exactly one judgment are the answer key.
TEST_SQL = """
CREATE OR REPLACE TEMP TABLE jr_truth AS
SELECT r.from_uid AS release_uid, any_value(r.to_uid) AS judgment_uid
FROM jr_ref_all r JOIN jr_docs f ON f.instrument_uid = r.from_uid AND f.doc_type = 'RELEASE'
JOIN jr_docs t ON t.instrument_uid = r.to_uid AND t.doc_type = 'JUDGMENT'
WHERE r.ref_type IN ('releases', 'satisfies_judgment')
GROUP BY r.from_uid HAVING count(DISTINCT r.to_uid) = 1
   AND r.from_uid NOT IN (SELECT from_uid FROM jr_ref_all x JOIN jr_docs d
                          ON d.instrument_uid = x.to_uid AND d.doc_type <> 'JUDGMENT');
"""

METRICS_SQL = """
WITH called AS (SELECT * FROM jr_link WHERE status IN ('paid_parties', 'maybe_paid')),
-- satisfactions able to pay each called judgment
able AS (SELECT p.judgment_uid, p.release_uid FROM jr_pair p
         WHERE p.judgment_uid IN (SELECT judgment_uid FROM called)),
judged AS (
    SELECT c.judgment_uid,
           c.judgment_uid IN (SELECT judgment_uid FROM jr_truth) AS is_right,
           c.judgment_uid NOT IN (SELECT judgment_uid FROM jr_truth)
             AND a.all_test AS is_wrong
    FROM called c
    JOIN (SELECT judgment_uid,
                 bool_and(release_uid IN (SELECT release_uid FROM jr_truth)) AS all_test
          FROM able GROUP BY judgment_uid) a USING (judgment_uid))
SELECT
  (SELECT count(*) FROM jr_truth) AS test_satisfactions,
  (SELECT count(DISTINCT judgment_uid) FROM jr_truth) AS test_judgments,
  (SELECT count(*) FROM jr_link l JOIN (SELECT DISTINCT judgment_uid FROM jr_truth) t
     USING (judgment_uid) WHERE l.status IN ('paid_parties', 'maybe_paid')) AS truth_called_paid,
  (SELECT count(*) FROM jr_link l JOIN (SELECT DISTINCT judgment_uid FROM jr_truth) t
     USING (judgment_uid) WHERE l.status = 'one_of_n') AS truth_one_of_n,
  (SELECT count(*) FROM jr_link l JOIN (SELECT DISTINCT judgment_uid FROM jr_truth) t
     USING (judgment_uid) WHERE l.status = 'unclear') AS truth_unclear,
  (SELECT count(*) FROM judged) AS called_paid,
  (SELECT count(*) FILTER (WHERE is_right) FROM judged) AS called_paid_right,
  (SELECT count(*) FILTER (WHERE is_wrong) FROM judged) AS called_paid_wrong,
  (SELECT count(*) FROM jr_link l JOIN jr_truth t ON t.judgment_uid = l.judgment_uid
     AND l.release_uid IS NOT NULL) AS named,
  (SELECT count(*) FROM jr_link l JOIN jr_truth t ON t.judgment_uid = l.judgment_uid
     AND t.release_uid = l.release_uid) AS named_right
"""


def hidden_test(lake: str, sources: list[str], hide_all: bool = False) -> dict[str, Any]:
    """Score the rule on sources whose satisfactions cite their judgments. The test hides the
    citations of satisfactions that cite exactly one judgment; with hide_all, every citation
    from a satisfaction is hidden (as in a county whose satisfactions cite nothing)."""
    con = release_links.connect()
    inputs_from_lake(con, lake, sources)
    con.execute("CREATE TEMP TABLE jr_ref_all AS SELECT * FROM jr_ref")
    con.execute(TEST_SQL)
    if hide_all:
        con.execute("DELETE FROM jr_cited")
    else:
        con.execute("DELETE FROM jr_cited WHERE from_uid IN (SELECT release_uid FROM jr_truth)")
    link(con)
    cur = con.execute(METRICS_SQL)
    row = cur.fetchone()
    assert row is not None
    out = dict(zip([d[0] for d in cur.description], row, strict=True))
    out["by_status"] = dict(
        con.execute("SELECT status, count(*) FROM jr_link GROUP BY 1 ORDER BY 1").fetchall()
    )
    return out


if __name__ == "__main__":  # pragma: no cover - the hidden-citation test on local lake folders
    import json
    import sys

    lake, *srcs = sys.argv[1:]
    for flag in (False, True):
        res = hidden_test(lake, srcs, hide_all=flag)
        print(json.dumps({"hide_all": flag, **res}, indent=1, default=str))
