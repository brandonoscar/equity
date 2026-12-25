"""Identity graph: every link a run made, as one edge list, and the chains they form.

Each matching step links two things on its own evidence: a debtor to an owner record
(resolve rules), debtor parties to one person (people), an owner company to a registry entity
and that entity to its role holders (entities), a debtor to a company (entities), a debtor to
a deed (transfers) or a bankruptcy case (bankruptcy). A chain of those (a debtor -> the LLC
whose tax bill goes to their home -> the LLC's registry entity -> its other properties) is
only visible once they are one graph. Runs last, on the same connection, after every step.

Nodes are typed ids: debtor:<party>, person:<person_id>, owner:<party>, parcel:<parcel_uid>,
company:<sos_id>, officer:<party>, case:<case_uid>. Edges carry the link type, the rule that
made it and its decision ('auto' or 'review'), so every chain can be re-derived and shown
with its weakest step.

Company networks: one officer across companies, an officer's own property, and companies
whose role holders share an address (see OFFICER_SQL); a role holder that is itself a
company, and one company under several registry ids (COMPANY_SQL).

Identifiers (EIN, NPI, SEC CIK, FCC FRN, USDOT, licenses, parcel ids, phone, email) join
the records that carry the same one (IDENT_SQL); records without one fall back to the name
and address rules, so an identifier only adds links.

Owner records that are one owner (same organization name in the state; same person name
sharing an address; same person name in one ZIP for review) are joined (same_owner, see
CLUSTER_SQL), so a debtor matched to one of a landlord's parcels reaches all of them.

A parcel ends a chain (co-owners of one house are not one owner): sets are built without
parcels, and a person reaches each parcel linked to a node of their set.

Components (connected sets) are computed twice: over 'auto' edges only (comp_auto: every
step is evidence a rule accepts on its own) and over all edges (comp_any: leads to review).
A company or officer node with more than HUB_MAX_DEGREE links is a hub (a registered agent
that serves thousands of companies, a bank): its edges are kept in graph_edges, but chains
never pass through it, or one agent would join every company it serves.

Outputs (Parquet in the state's derived folder, git-ignored: they name people):
  graph_edges   src, dst, link, rule_id, decision
  graph_nodes   node, kind, comp_auto, comp_any, hub
  households    person_id, owner record and parcel of a likely spouse or relative at the
                same address (same surname, another first name): not liable, never a reach
  person_reach  person_id, parcel_uid, strength ('auto' when the parcel is in the person's
                comp_auto, else 'review'), direct (the person's own debtor-owner match)
"""

from __future__ import annotations

from pathlib import Path

import duckdb

# Links a company or officer node may have before it is a hub that chains do not cross.
# TODO(Brandon): confirm 50.
HUB_MAX_DEGREE = 50
# An identifier more records than this carry (a registered agent's EIN, a law firm's phone,
# a placeholder like 000000000) identifies no one: its records are not joined by it.
# TODO(Brandon): confirm 20.
ID_MAX_SHARED = 20


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [table]
    ).fetchone()
    return bool(row and row[0])


EDGES: dict[str, str] = {
    # table -> SELECT src, dst, link, rule_id, decision
    "person_of": "SELECT 'debtor:' || party_id, 'person:' || person_id, 'same_person', "
    "'people', 'auto' FROM person_of",
    "matches": "SELECT 'debtor:' || debtor_party_id, "
    "CASE WHEN owner_party_id IS NULL THEN 'parcel:' || parcel_uid "
    "ELSE 'owner:' || owner_party_id END, 'debtor_owner', rule_id, decision FROM matches",
    "owner_companies": "SELECT 'owner:' || owner_party_id, 'company:' || sos_id, "
    "'owner_company', 'org_name_registry', "
    "CASE WHEN ambiguous THEN 'review' ELSE 'auto' END FROM owner_companies",
    "company_people": "SELECT 'company:' || sos_id, 'officer:' || party_id, 'role_holder', "
    "coalesce(role, 'role'), 'auto' FROM company_people",
    "debtor_companies": "SELECT 'debtor:' || debtor_party_id, 'company:' || sos_id, "
    "'debtor_company', rule_id, decision FROM debtor_companies",
    "transfer_flags": "SELECT 'debtor:' || debtor_party_id, 'parcel:' || parcel_uid, "
    "'transfer', rule_id, decision FROM transfer_flags",
    "bankruptcy_flags": "SELECT 'debtor:' || debtor_party_id, 'case:' || case_uid, "
    "'bankruptcy', rule_id, decision FROM bankruptcy_flags",
}

# Owner records that are one owner, for every owner already in the graph (owner rolls keep
# one record per parcel, so a landlord's five parcels are five records):
#   owner_org_name      the same organization name in the run's state: a registered name is
#                       unique within a state                                      auto
#   owner_name_address  the same person name (and suffix), sharing a mailing or property
#                       address (or its building without the unit)                 auto
#   owner_name_zip      the same person name and suffix with a mailing address in one ZIP
#                       (a common name in a ZIP is not one person)                 review
# Each group is a star around its smallest record id, so the edges grow with the records.
# A joint or trust variant of an owner string is not its own owner, so it groups nothing.
# The owner records the graph holds so far. Only their ends of the edges are read: a big
# registry adds tens of millions of links whose other end is a company.
OWNERS_SQL = """
CREATE OR REPLACE TEMP TABLE g_owner AS
SELECT DISTINCT substr(node, 7) AS party_id FROM (
    SELECT src AS node FROM graph_edges WHERE starts_with(src, 'owner:')
    UNION ALL
    SELECT dst FROM graph_edges WHERE starts_with(dst, 'owner:'));
"""

CLUSTER_SQL = """
CREATE OR REPLACE TEMP TABLE g_seed AS
SELECT DISTINCT CASE WHEN o.party_kind = 'org' THEN 'org:' || o.org_name_norm
                     ELSE 'person:' || o.name_key END AS k
FROM owners o
WHERE o.party_id IN (SELECT party_id FROM g_owner)
  AND coalesce(o.name_variant, 'alias') = 'alias'
  AND ((o.party_kind = 'org' AND coalesce(o.org_name_norm, '') <> '')
       OR (o.party_kind <> 'org' AND name_words(o.name_key) >= 2));
CREATE OR REPLACE TEMP TABLE g_group AS
WITH s AS MATERIALIZED (  -- the seeded names' owners first: every owner's addresses do not fit
    SELECT * FROM (
        SELECT party_id, party_kind, suffix_key, mail_zip, mail_key, situs_key,
               CASE WHEN party_kind = 'org' THEN 'org:' || org_name_norm
                    ELSE 'person:' || name_key END AS k
        FROM owners WHERE coalesce(name_variant, 'alias') = 'alias')
    WHERE k IN (SELECT k FROM g_seed)
), c AS MATERIALIZED (
    SELECT s.party_id, s.party_kind, s.suffix_key, s.mail_zip, s.k,
           coalesce(mb.base_key, s.mail_key) AS mail, coalesce(sb.base_key, s.situs_key) AS situs
    FROM s
    LEFT JOIN addr_base mb ON mb.addr_key = s.mail_key
    LEFT JOIN addr_base sb ON sb.addr_key = s.situs_key
)
SELECT DISTINCT party_id, k AS grp, 'owner_org_name' AS rule_id, 'auto' AS decision
FROM c WHERE party_kind = 'org'
UNION ALL
SELECT DISTINCT party_id, k || '|' || suffix_key || '|' || a, 'owner_name_address', 'auto'
FROM (SELECT party_id, k, suffix_key, mail AS a FROM c WHERE party_kind <> 'org'
      UNION SELECT party_id, k, suffix_key, situs FROM c WHERE party_kind <> 'org')
WHERE a IS NOT NULL
UNION ALL
SELECT DISTINCT party_id, k || '|' || suffix_key || '|zip:' || mail_zip, 'owner_name_zip', 'review'
FROM c WHERE party_kind <> 'org' AND mail_zip IS NOT NULL;
INSERT INTO graph_edges
WITH hub AS (SELECT grp, rule_id, min(party_id) AS h FROM g_group GROUP BY grp, rule_id)
SELECT DISTINCT 'owner:' || g.party_id, 'owner:' || hub.h, 'same_owner', g.rule_id, g.decision
FROM g_group g JOIN hub USING (grp, rule_id)
WHERE g.party_id <> hub.h;
"""

# Company networks, from the registries' role holders (company_people):
#   same_officer      one person (same name and suffix, same address or its building) holding
#                     roles in several companies: their officer records are one node (auto)
#   officer_owner     an officer who owns property in their own name at their filing address
#                     (or its building): a company debtor reaches its officers' homes (auto)
#   shared_address    companies whose role holders file from one address (review); an
#                     address many companies use (a registered agent, a law firm) makes its
#                     star centre a hub, which chains do not cross
OFFICER_SQL = """
CREATE OR REPLACE TEMP TABLE g_officer AS
SELECT DISTINCT party_id, sos_id, name_key, suffix_key, party_kind, addr_key,
       coalesce(base_key, addr_key) AS place
FROM company_people WHERE addr_key IS NOT NULL;
INSERT INTO graph_edges
WITH grp AS (
    SELECT party_id, name_key || '|' || suffix_key || '|' || place AS g FROM g_officer
    WHERE party_kind <> 'org' AND name_words(name_key) >= 2
), hub AS (SELECT g, min(party_id) AS h FROM grp GROUP BY g)
SELECT DISTINCT 'officer:' || grp.party_id, 'officer:' || hub.h, 'same_officer',
       'officer_name_address', 'auto'
FROM grp JOIN hub USING (g) WHERE grp.party_id <> hub.h;
INSERT INTO graph_edges
SELECT DISTINCT 'officer:' || c.party_id, 'owner:' || o.party_id, 'officer_owner',
       'officer_name_address', 'auto'
FROM g_officer c JOIN owners o ON o.name_key = c.name_key
JOIN addr_alias aa ON aa.k = c.addr_key AND aa.k2 IN (o.mail_key, o.situs_key)
WHERE c.party_kind <> 'org' AND o.party_kind <> 'org' AND name_words(c.name_key) >= 2
  AND NOT suffix_conflict(c.suffix_key, o.suffix_key)
  AND coalesce(o.name_variant, 'alias') = 'alias';
INSERT INTO graph_edges
WITH hub AS (SELECT place, min(sos_id) AS h FROM g_officer GROUP BY place
             HAVING count(DISTINCT sos_id) > 1)
SELECT DISTINCT 'company:' || c.sos_id, 'company:' || hub.h, 'shared_address',
       'role_holder_address', 'review'
FROM g_officer c JOIN hub USING (place) WHERE c.sos_id <> hub.h;
"""

# Companies owned by companies: a role holder that is itself an organization (an LLC whose
# member is another LLC) is that organization's registry entity (member_company: auto when
# one entity has the name, review when several do). Entities with one name under several
# registry ids (a company in a state registry and a national list, or registered in more
# than one state) are joined for review (same_company_name).
COMPANY_SQL = """
INSERT INTO graph_edges
SELECT DISTINCT 'officer:' || c.party_id, 'company:' || b.sos_id, 'member_company',
       'org_name_registry', CASE WHEN i.ambiguous THEN 'review' ELSE 'auto' END
FROM company_people c JOIN biz_key_id i ON i.org_key = org_key(c.name)
JOIN biz b ON b.sos_id = i.sos_id
WHERE (c.party_kind = 'org' OR org_key(c.name) <> upper(trim(c.name)))
  AND org_key(c.name) <> '' AND b.sos_id <> c.sos_id;
INSERT INTO graph_edges
SELECT DISTINCT 'company:' || k.sos_id, 'company:' || f.sos_id, 'same_company_name',
       'org_name_registry', 'review'
FROM biz_key_id k JOIN (SELECT org_key, min(sos_id) AS sos_id FROM biz_key_id
                        WHERE ambiguous GROUP BY org_key) f ON f.org_key = k.org_key
WHERE k.sos_id <> f.sos_id;
"""

# Households: a debtor and an owner record at one address (or its building) whose names share
# a full word (the surname) and differ only in a real first name on each side (JOHN SMITH /
# MARY SMITH; first_names). A spouse or relative does not owe the debt and does not own for
# the debtor: these edges have decision 'household' and join no set (comp_auto, comp_any).
HOUSEHOLD_SQL = """
CREATE OR REPLACE TEMP TABLE households AS
WITH n AS MATERIALIZED (  -- names first (resolve.addr_names), then whose they are
    SELECT *, list_filter(string_split(d_name, ' '),
                          lambda w: list_contains(string_split(o_name, ' '), w))[1] AS surname
    FROM addr_names
    WHERE name_words(d_name) = 2 AND name_words(o_name) = 2
      AND len(name_only(d_name, o_name)) = 1 AND len(name_only(o_name, d_name)) = 1
      AND length(list_filter(string_split(d_name, ' '),
                             lambda w: list_contains(string_split(o_name, ' '), w))[1]) >= 2
      AND name_only(d_name, o_name)[1] IN (SELECT name FROM first_names)
      AND name_only(o_name, d_name)[1] IN (SELECT name FROM first_names)
      AND nick_key(d_name) <> nick_key(o_name)
)
SELECT DISTINCT po.person_id, o.party_id AS owner_party_id, o.parcel_uid, d.raw_name AS debtor_name,
       n.o_name AS owner_name_key, n.o_addr AS addr_key, n.surname
FROM n JOIN debtors d ON d.addr_key = n.d_addr AND d.name_key = n.d_name
                     AND d.suffix_key = n.d_suffix
JOIN person_of po ON po.party_id = d.party_id
JOIN o_by_addr o ON o.k = n.o_addr AND o.name_key = n.o_name AND o.suffix_key = n.o_suffix
WHERE d.party_kind <> 'org';
INSERT INTO graph_edges
SELECT DISTINCT 'person:' || person_id, 'owner:' || owner_party_id, 'household',
       'same_surname_address', 'household'
FROM households;
"""

# Identifiers (party_identifier): records that carry the same identifier are one party or
# entity (same_id, rule 'id:<type>'): auto, except a phone, which a household or an office
# shares (review). Values are compared normalized (digits for numbers, lower case for
# email; a license with its issuer). A record without an identifier is untouched: it still
# links by name and address, so an identifier only adds links and never blocks one. An
# identifier more than ID_MAX_SHARED records carry joins nothing.
IDENT_SQL = """
CREATE OR REPLACE TEMP TABLE g_ident AS
WITH v AS (
    SELECT party_id, sos_id, lower(trim(id_type)) AS id_type, issuer,
           CASE lower(trim(id_type))
             WHEN 'email' THEN lower(trim(id_value))
             WHEN 'license' THEN upper(regexp_replace(id_value, '[^0-9A-Za-z]', '', 'g'))
             WHEN 'parcel' THEN upper(regexp_replace(id_value, '[^0-9A-Za-z]', '', 'g'))
             WHEN 'other' THEN upper(trim(id_value))
             WHEN 'phone' THEN regexp_replace(regexp_replace(id_value, '[^0-9]', '', 'g'),
                                               '^1([0-9]{{10}})$', '\\1')
             ELSE ltrim(regexp_replace(id_value, '[^0-9]', '', 'g'), '0') END AS norm
    FROM g_party_identifier WHERE id_type IS NOT NULL AND id_value IS NOT NULL
), ok AS (
    SELECT *, id_type || ':' || CASE WHEN id_type = 'license'
                                     THEN upper(coalesce(issuer, '')) || ':' ELSE '' END
              || norm AS k
    FROM v
    WHERE norm <> ''
      AND (id_type <> 'email' OR regexp_matches(norm, '^[^@ ]+@[^@ ]+[.][^@ ]+$'))
      AND (id_type <> 'phone' OR length(norm) = 10)
      AND (id_type <> 'ein' OR length(norm) BETWEEN 7 AND 9)
      AND (id_type <> 'npi' OR length(norm) = 10)
)
SELECT DISTINCT n.node, ok.k, ok.id_type FROM ok, LATERAL (
    SELECT 'debtor:' || ok.party_id AS node WHERE ok.party_id IN (SELECT party_id FROM debtors)
    UNION ALL SELECT 'owner:' || ok.party_id WHERE ok.party_id IN (SELECT party_id FROM owners)
    UNION ALL SELECT 'officer:' || ok.party_id WHERE {officers}
    UNION ALL SELECT 'company:' || ok.sos_id WHERE ok.sos_id IS NOT NULL
) n;
INSERT INTO graph_edges
WITH grp AS (
    SELECT k, id_type, min(node) AS h FROM g_ident GROUP BY k, id_type
    HAVING count(DISTINCT node) BETWEEN 2 AND {max_shared}
)
SELECT DISTINCT i.node, grp.h, 'same_id', 'id:' || i.id_type,
       CASE WHEN i.id_type = 'phone' THEN 'review' ELSE 'auto' END
FROM g_ident i JOIN grp USING (k, id_type) WHERE i.node <> grp.h;
"""

# Every owner record in the graph owns its parcel.
OWNS_SQL = """
INSERT INTO graph_edges
SELECT DISTINCT 'owner:' || o.party_id, 'parcel:' || o.parcel_uid, 'owns', 'owner_roll', 'auto'
FROM owners o
WHERE o.parcel_uid IS NOT NULL
  AND o.party_id IN (SELECT party_id FROM g_owner);
"""

NODES_SQL = """
CREATE OR REPLACE TEMP TABLE graph_nodes AS
WITH deg AS (
    SELECT node, count(*) AS degree FROM (
        SELECT src AS node FROM graph_edges UNION ALL SELECT dst FROM graph_edges)
    GROUP BY node
)
SELECT node, split_part(node, ':', 1) AS kind,
       split_part(node, ':', 1) IN ('company', 'officer') AND degree > {hub_max} AS hub
FROM deg WHERE node IS NOT NULL;
"""


def _components(con: duckdb.DuckDBPyConnection, decisions: tuple[str, ...], col: str) -> None:
    """Label every node with the smallest node id it reaches over edges whose decision is in
    `decisions` and that touch no hub and no parcel. A parcel ends a chain: two co-owners of
    one house are not one owner, so the house joins nothing."""
    allowed = ", ".join(f"'{d}'" for d in decisions)
    # Numbers stand in for the node ids, and only nodes with such an edge take part: New York
    # has tens of millions of nodes, whose text did not fit in the recursion's memory.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE g_num AS
        SELECT node, CAST(row_number() OVER () AS INTEGER) AS id
        FROM graph_nodes WHERE NOT hub AND kind <> 'parcel';
        CREATE OR REPLACE TEMP TABLE g_adj AS
        WITH e AS (
            SELECT s.id AS a, d.id AS b
            FROM graph_edges g JOIN g_num s ON s.node = g.src JOIN g_num d ON d.node = g.dst
            WHERE g.decision IN ({allowed}))
        SELECT a, b FROM e UNION SELECT b, a FROM e;
    """)  # noqa: S608 - decisions are constants
    # Minimum-label propagation as one recursive query: USING KEY keeps one row per node,
    # and each round revisits only the nodes whose label just fell (recurring.g_cc is the
    # whole table so far), so it ends when no label changes. Same result as the old
    # pass-by-pass loop (tests/test_graph.py checks both on random graphs), with no cap.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE g_lab AS
        WITH RECURSIVE g_cc(id, comp) USING KEY (id) AS (
            SELECT DISTINCT a, a FROM g_adj
            UNION
            (SELECT e.b AS id, min(c.comp) AS comp
             FROM g_cc c JOIN g_adj e ON e.a = c.id
             JOIN recurring.g_cc r ON r.id = e.b
             WHERE c.comp < r.comp
             GROUP BY e.b)
        )
        SELECT id, comp FROM g_cc;
        DROP TABLE g_adj;
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE graph_nodes AS
        WITH l AS (SELECT n.node, g_lab.comp FROM g_lab JOIN g_num n USING (id)),
        first AS (SELECT comp, min(node) AS node FROM l GROUP BY comp),
        named AS (SELECT l.node, first.node AS comp FROM l JOIN first USING (comp))
        SELECT g.*, coalesce(named.comp, g.node) AS {col}
        FROM graph_nodes g LEFT JOIN named USING (node);
        DROP TABLE g_lab;
        DROP TABLE g_num;
    """)  # noqa: S608 - col is a constant


# A person reaches every parcel linked to a node of their set: 'auto' when the person's
# automatic set holds a node with an automatic link to it, else 'review'. A set held together
# by review links can be a city's worth of landlords (New York has one of 6,602 people and
# 21,030 parcels: 139 million pairs, each saying next to nothing), so a set with more than
# REACH_PAIRS_MAX pairs lists its automatic reach only; g_big holds those sets.
REACH_PAIRS_MAX = 1_000_000
REACH_SQL = """
CREATE OR REPLACE TEMP TABLE g_person AS
SELECT node, comp_auto, comp_any FROM graph_nodes WHERE kind = 'person';
CREATE OR REPLACE TEMP TABLE g_lot AS
SELECT n.comp_any, n.comp_auto, e.lot, bool_or(e.decision = 'auto') AS auto
FROM (SELECT src AS node, dst AS lot, decision FROM graph_edges WHERE starts_with(dst, 'parcel:')
      UNION ALL
      SELECT dst, src, decision FROM graph_edges WHERE starts_with(src, 'parcel:')) e
JOIN graph_nodes n ON n.node = e.node
GROUP BY ALL;
CREATE OR REPLACE TEMP TABLE g_big AS
SELECT comp_any FROM (SELECT comp_any, count(*) AS n FROM g_person GROUP BY comp_any) p
JOIN (SELECT comp_any, count(DISTINCT lot) AS n FROM g_lot GROUP BY comp_any) l USING (comp_any)
WHERE p.n * l.n > {pairs_max};
CREATE OR REPLACE TEMP TABLE person_reach AS
WITH direct AS (
    SELECT DISTINCT 'person:' || po.person_id AS node, 'parcel:' || m.parcel_uid AS lot
    FROM matches m JOIN person_of po ON po.party_id = m.debtor_party_id
    WHERE m.decision = 'auto'
), r AS (
    SELECT p.node, l.lot, bool_or(l.comp_auto = p.comp_auto AND l.auto) AS auto
    FROM g_person p JOIN g_lot l ON l.comp_any = p.comp_any
    WHERE p.comp_any NOT IN (SELECT comp_any FROM g_big)
    GROUP BY p.node, l.lot
    UNION ALL
    SELECT p.node, l.lot, true
    FROM g_person p JOIN g_lot l ON l.comp_auto = p.comp_auto
    WHERE l.auto AND p.comp_any IN (SELECT comp_any FROM g_big)
)
SELECT substr(r.node, 8) AS person_id, substr(r.lot, 8) AS parcel_uid,
       CASE WHEN r.auto THEN 'auto' ELSE 'review' END AS strength,
       (r.node, r.lot) IN (SELECT (node, lot) FROM direct) AS direct
FROM r;
DROP TABLE g_person;
DROP TABLE g_lot;
"""


def compute(
    con: duckdb.DuckDBPyConnection, lake: Path | None = None, sources: list[str] | None = None
) -> None:
    con.execute("CREATE OR REPLACE TEMP TABLE graph_edges (src VARCHAR, dst VARCHAR, "
                "link VARCHAR, rule_id VARCHAR, decision VARCHAR)")  # fmt: skip
    for table, select in EDGES.items():
        if _has(con, table):
            con.execute(f"INSERT INTO graph_edges SELECT DISTINCT * FROM ({select})")  # noqa: S608
    if lake is not None and sources:
        from equity.matching.resolve import _view

        _view(con, "g_party_identifier", lake, sources, "party_identifier")
        officers = ("ok.party_id IN (SELECT party_id FROM company_people)"
                    if _has(con, "company_people") else "false")  # fmt: skip
        con.execute(IDENT_SQL.format(officers=officers, max_shared=int(ID_MAX_SHARED)))
    if _has(con, "owners") and _has(con, "addr_base"):
        con.execute(OWNERS_SQL)
        con.execute(CLUSTER_SQL)
    if _has(con, "company_people") and _has(con, "addr_alias"):
        con.execute(OFFICER_SQL)
    if _has(con, "company_people") and _has(con, "biz_key_id"):
        con.execute(COMPANY_SQL)
    if _has(con, "addr_names") and _has(con, "first_names"):
        con.execute(HOUSEHOLD_SQL)
    else:
        con.execute("CREATE OR REPLACE TEMP TABLE households (person_id VARCHAR, "
                    "owner_party_id VARCHAR, parcel_uid VARCHAR, debtor_name VARCHAR, "
                    "owner_name_key VARCHAR, addr_key VARCHAR, surname VARCHAR)")  # fmt: skip
    con.execute(OWNERS_SQL)  # again: the steps above added owners
    con.execute(OWNS_SQL)
    con.execute(NODES_SQL.format(hub_max=int(HUB_MAX_DEGREE)))
    _components(con, ("auto",), "comp_auto")
    _components(con, ("auto", "review"), "comp_any")
    con.execute(REACH_SQL.format(pairs_max=int(REACH_PAIRS_MAX)))


TABLES = ("graph_edges", "graph_nodes", "person_reach", "households")


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    def one(sql: str, *params: object) -> object:
        row = con.execute(sql, list(params)).fetchone()
        return None if row is None else row[0]

    return {
        "edges_by_link": dict(con.execute(
            "SELECT link, count(*) FROM graph_edges GROUP BY 1 ORDER BY 1").fetchall()),
        "nodes": one("SELECT count(*) FROM graph_nodes"),
        "hubs": one("SELECT count(*) FROM graph_nodes WHERE hub"),
        "components_auto": one("SELECT count(DISTINCT comp_auto) FROM graph_nodes"),
        "components_any": one("SELECT count(DISTINCT comp_any) FROM graph_nodes"),
        "largest_component_auto": one(
            "SELECT max(n) FROM (SELECT count(*) AS n FROM graph_nodes GROUP BY comp_auto)"),
        "largest_component_any": one(
            "SELECT max(n) FROM (SELECT count(*) AS n FROM graph_nodes GROUP BY comp_any)"),
        # People who reach a parcel only through a chain (no direct match of their own).
        "people_reaching_parcels_by_chain_auto": one(
            "SELECT count(DISTINCT person_id) FROM person_reach WHERE strength = 'auto' "
            "AND NOT direct AND person_id NOT IN "
            "(SELECT person_id FROM person_reach WHERE direct)"),
        "parcels_reached_by_chain_auto": one(
            "SELECT count(*) FROM person_reach WHERE strength = 'auto' AND NOT direct"),
        "household_links": one("SELECT count(*) FROM households"),
        "parcels_reached_review": one(
            "SELECT count(*) FROM person_reach WHERE strength = 'review'"),
        # Sets too big to list what they reach through review links (REACH_PAIRS_MAX).
        "sets_with_review_reach_not_listed": one("SELECT count(*) FROM g_big"),
    }  # fmt: skip
