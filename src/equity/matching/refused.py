"""Debtors that are really the creditor: refused before matching. Exact rules, no AI.

A city, county, treasurer or state named as the debtor is nearly always the creditor printed on
the wrong side, and its property cannot be levied on; so is a debtor with the name of the same
debt's own creditor. CLAUDE.md: "Reject: the creditor itself (cities, treasurers, the state)".
`refuse` takes such debtor rows out of the run's `debtors` before anything is matched and keeps
each in `refused_debtors` with the reason, so nothing goes missing silently:

  government    the printed name is a public body's (GOVERNMENT, OFFICE) and holds no word of a
                private one (PRIVATE): CITY OF BRIDGES PIZZA LLC and a church stay debtors, the
                City of Temple does not (PUBLIC_ANYWAY). So are a county by its own name
                (BELL COUNTY, checked against the Census list), a public agency (BODY: a housing
                authority, a land bank, a school or utility district, a state department) and
                either as trustee: tax rolls name them as the owner of land already seized. A
                party the source calls a person is never refused by this rule.
  own_creditor  the debtor has the same name words as a creditor of the same debt (a recorded
                document's creditor, or the holder of the judgment, else its case's creditor; two
                words or more). A father is not his son (JR on one side only), nor a person the
                company of the same name (TESTOWNER ECHO & CO)

Only that party's row goes: the debt's other debtors stay and match as before. A real judgment
against a public body goes too: owner's ruling, 2026-12-28 ("Yes, keep them out"). Each one is
kept in refused_debtors with its reason.
"""

from __future__ import annotations

import re
from functools import cache

import duckdb

from equity.discovery import STATES
from equity.geo import counties

GOVERNMENT = (
    r"^(THE )?(CITY|COUNTY|STATE|TOWN|VILLAGE|TOWNSHIP|BOROUGH|COMMONWEALTH) OF |"
    # The United States itself or one of its agencies: "UNITED STATES STEEL" is a company.
    r"^(THE )?UNITED STATES( OF AMERICA)?( THE| ET AL)?($|[,.;:(])|"
    r"^(THE )?UNITED STATES( OF AMERICA)?[ ,-]+(DEPARTMENT|DEPT|GOVERNMENT|TREASURY|"
    r"POSTAL SERVICE|ARMY|NAVY|"
    r"AIR FORCE|COAST GUARD|MARSHALS?|FOREST SERVICE|GENERAL SERVICES|VETERANS|"
    r"ENVIRONMENTAL PROTECTION|TRUSTEE|ATTORNEY)\b|"
    r"^(THE )?CITY (AND|&) COUNTY OF |^U\.? ?S\.? ?A\.?$|^U\.? ?S\.? OF AMERICA\b|"
    r"^I\.? ?R\.? ?S\.?$"
)
# An office named anywhere in the string, unless someone is named before it: "TESTOWNER ALPHA AND
# UNITED STATES OF AMERICA (INTERNAL REVENUE SERVICE)" is an owner and a junior lienholder.
OFFICE = (
    r"\b(COUNTY|CITY|STATE|TOWN|TOWNSHIP|PARISH|TAX|OF) (\w+ )?TREASURER\b|"
    r"^(THE )?TREASURER\b|\b(DEPARTMENT|DEPT) OF REVENUE\b|\bINTERNAL REVENUE SERVICE\b"
)
JOINED = (
    r"(\bAND\b|&|;|\bA/?K/?A\b).*"
    r"(\bUNITED STATES\b|\bINTERNAL REVENUE\b|\bDEPARTMENT OF REVENUE\b|\bTREASURER\b)"
)
# The same with a comma or a slash, where what comes first is not itself a public body:
# "DEPARTMENT OF THE TREASURY, INTERNAL REVENUE SERVICE" is one name.
PUBLIC_WORD = r"\b(DEPARTMENT|DEPT|UNITED STATES|TREASURY|COUNTY|CITY|STATE|COMMONWEALTH|TOWN)\b"
# A tax agency printed after an owner's name: "TESTOWNER, ALPHA (INTERNAL REVENUE SERVICE)".
AGENCY_AFTER = (
    r"\s*([,/(]| - | OR )\s*(THE )?"
    r"(UNITED STATES|INTERNAL REVENUE|DEPARTMENT OF REVENUE|DEPARTMENT OF THE TREASURY).*$"
)
# Public bodies whose own name holds a word of PRIVATE: Temple TX, Falls Church VA, a state's trust.
PUBLIC_ANYWAY = (
    r"^(THE )?(CITY|TOWN|VILLAGE|TOWNSHIP) OF "
    r"(TEMPLE( TERRACE| CITY)?|PLAZA|FALLS CHURCH|CHURCH (HILL|POINT))"
    r"(,? (TX|TEXAS|FL|FLORIDA|CA|CALIFORNIA|ND|NORTH DAKOTA|VA|VIRGINIA|TN|TENNESSEE|LA|LOUISIANA"
    r"|MD|MARYLAND|GA|GEORGIA))?$|"
    r"^(THE )?(STATE|COMMONWEALTH) OF .*\bTRUST( FUND)?$"
)
# CORPORATION is not here: cities print "A MUNICIPAL CORPORATION". A public guardian is named for
# the person who owes.
PRIVATE = (
    r"\b(LLC|L\.? ?L\.? ?C|INC|INCORPORATED|LTD|LIMITED|L\.? ?P|LLP|PARTNERSHIP|"
    r"PARTNERS|CORP|COMPANY|ENTERPRISES|"
    r"CHURCH|MINISTRY|MINISTRIES|WORSHIP|CONDOMINIUMS?|CONDO|HOMEOWNERS|OWNERS|"
    r"ASSOCIATION|ASSOC|ASSN|HOA|APARTMENTS?|FOUNDATION|CREDIT UNION|ACADEMY|GUARDIAN|"
    r"REALTY|TRUST|HOLDINGS|PROPERTIES|INVESTMENTS|PLAZA|TOWNHOMES|TOWNHOUSES|TEMPLE|"
    r"TABERNACLE|TOWNHOUSE|TOWNHOME|CONDOS|POA|LLLP|SHOPPING CENTER|MOBILE HOME PARK|FELLOWSHIP|"
    r"SALON|COFFEE)\b|"
    r"\bSTATE OF (THE ARTS?|MIND)\b|"
    r"\bCITY OF (HOPE|LIGHT|LIFE|LOVE|JOY|FAITH|GOD|REFUGE|DREAMS|ANGELS?)\b"
)
# Words that make a creditor of a person's name a company; name_key drops some of them.
COMPANY = (
    r"\b(CO|COMPANY|INC|INCORPORATED|LLC|L\.L\.C|CORP|CORPORATION|LTD|LIMITED|LP|LLP|PLLC|PC|"
    r"ASSOCIATES|ENTERPRISES|BANK|TRUST)\b"
)
# Public agencies known by what they are, not by "CITY OF". Not here: universities and colleges
# (many are private), FANNIE MAE and FREDDIE MAC (private lenders), and "CINCINNATI CITY OF"
# (a cut-off name can end so).
BODY = (
    r"\bHOUSING AUTH(ORITY)?\b|\b(REDEVELOPMENT|TRANSIT|PORT) AUTHORITY\b|\bLAND REUTILIZATION\b|"
    r"\bLAND ?BANK( AUTHORITY)?$|^VETERANS LAND BOARD\b|^TEXAS VETERANS LAND BOARD$|"
    r"\bBOARD OF (EDUCATION|(COUNTY )?COMMISSIONERS|COUNTY COMMRS)\b|\bCOMMRS BOARD OF$|"
    r"\b(INDEPENDENT|IND) SCHOOL DIST(RICT)?\b|\bSCHOOL DIST(RICT)?( OF\b.*)?$|"
    r"[A-Z] ISD( TRUSTEES?)?$|[A-Z] MUD( (NO|#) ?[0-9]+)?( TRUSTEES?)?$|"
    r"\bMUNICIPAL UTILITY DIST(RICT)?\b|\bWATER CONTROL$|\bAPPRAISAL DISTRICT\b|"
    r"^[A-Z]+( [A-Z]+)? TOWNSHIP( BOARD OF.*)?$|^MUNICIPALITY OF |"
    r"^TEXAS PARKS$|^OFFICE OF THE DISTRICT AT"
)
# A department of a state, or one named alone: "TEXAS DEPARTMENT OF TRANSPORTATION".
DEPARTMENT = r"^(THE )?(({states}|PA COMM) )?(DEPARTMENT|DEPT) OF [A-Z]"
# These hold a word of PRIVATE and are public anyway: a land bank is a corporation by law, and a
# county or school district holds seized land "IN TRUST".
BODY_ANYWAY = (
    r"\bCOUNTY LAND REUTILIZATION CORP(ORATION)?$|^TEMPLE (ISD|INDEPENDENT SCHOOL DIST)|"
    r"\b(COUNTY|ISD|DISTRICT)( ET ?AL)? IN TRUST( ET ?AL)?$"
)
# The rest of a county's name as an owner or debtor: "BELL COUNTY TRUSTEE", "KENT COUNTY LAND" (a
# land bank's name cut off). Any other word makes it someone else's: BELL COUNTY FARM BUREAU.
COUNTY_NAME = (
    r"^(?:THE )?(.+?) COUNTY(?: LAND| BOARD OF| (?:{states}))?"
    r"(?: ET ?AL)?(?: IN TRUST)?(?: TRUSTEES?)?(?: ET ?AL)?$"
)
# Someone named before the body: "TESTOWNER ALPHA & TEST HOUSING AUTHORITY".
FIRST_NAMED = r"\s+(AND|OR|A/?K/?A)\s.*$|\s*[,;/&(].*$"


@cache
def _county_names() -> str:
    """The names of the country's counties as a SQL list: 'BELL', 'SAN PATRICIO'."""
    found = {re.sub(r" COUNTY$", "", c.name.upper()) for c in counties()
             if c.name.endswith(" County")}  # fmt: skip
    names = sorted(found | {n.replace("'", "").replace(".", "") for n in found})
    return ", ".join("'" + n.replace("'", "''") + "'" for n in names)


def _is_body(owner: str) -> str:
    """SQL: whether the name in `owner` (upper case, trimmed) is a county or a public agency."""
    head = f"trim(regexp_replace({owner}, '{FIRST_NAMED}', ''))"
    states = "|".join(sorted(n.upper() for n in STATES))
    department = DEPARTMENT.format(states=states)
    county = COUNTY_NAME.format(states=states)
    return (
        # A name cut at its comma was a company's: "TESTVILLE HOUSING AUTHORITY," LLC.
        f"(NOT ends_with({owner}, ',')"
        f" AND (regexp_matches({head}, '{BODY}') OR regexp_matches({head}, '{department}')"
        f" OR regexp_extract({head}, '{county}', 1) IN ({_county_names()}))"
        f" AND NOT contains({owner}, 'FEDERAL LAND BANK')"
        f" AND (NOT regexp_matches({owner}, '{PRIVATE}')"
        f" OR regexp_matches({owner}, '{BODY_ANYWAY}')))"
    )


# A name after "c/o" is only where the mail goes.
CARE_OF = r"(\s+C\s?/\s?[O0]\s|\s+%\s?).*$"


def is_public(name: str) -> str:
    """SQL: whether the printed name in the SQL expression `name` is a public body's."""
    owner = f"upper(trim(regexp_replace({name}, '{CARE_OF}', '', 'i')))"
    first = f"trim(split_part(replace({owner}, '/', ','), ',', 1))"
    someone_first = (
        f"(regexp_matches({owner}, '[,/]') AND contains({first}, ' ')"
        f" AND NOT regexp_matches({first}, '{OFFICE}|{PUBLIC_WORD}'))"
    )
    before = f"trim(regexp_replace({owner}, '{AGENCY_AFTER}', ''))"
    owner_first = (
        f"({before} <> {owner} AND regexp_matches({before}, '[^ ,]+[ ,]+[^ ,]+')"
        f" AND NOT regexp_matches({before}, '{OFFICE}|{PUBLIC_WORD}|BUREAU|DIVISION'))"
    )
    return (
        f"({_is_body(owner)} OR"
        f" (regexp_matches({owner}, '{GOVERNMENT}') OR regexp_matches({owner}, '{OFFICE}')"
        f" AND NOT regexp_matches({owner}, '{JOINED}') AND NOT {someone_first}"
        f" AND NOT {owner_first})"
        f" AND (NOT regexp_matches({owner}, '{PRIVATE}')"
        f" OR regexp_matches({owner}, '{PUBLIC_ANYWAY}')))"
    )


# A court case's creditor; its plaintiff only where it names none, for a plaintiff can lose and owe
# the judgment.
CASE_CREDITOR = (
    " AND (cp.role = 'creditor' OR cp.role = 'plaintiff' AND cp.case_uid NOT IN"
    " (SELECT case_uid FROM c_cp WHERE role = 'creditor' AND case_uid IS NOT NULL))"
)


def _creditors(tables: set[str]) -> str:
    """(debt, creditor name) of every debt in the run."""
    parts = [
        "SELECT ip.instrument_uid AS uid, p.raw_name FROM d_ip ip"
        " JOIN d_party p ON p.party_id = ip.party_id WHERE ip.role = 'creditor'"
    ]
    if "c_judg" in tables:
        parts.append(
            "SELECT j.judgment_uid, p.raw_name FROM c_judg j"  # noqa: S608 - fixed text
            " JOIN c_cp cp ON cp.case_uid = j.case_uid"
            " JOIN c_party p ON p.party_id = cp.party_id"
            " WHERE j.judgment_uid NOT IN"
            " (SELECT claim_uid FROM c_holder WHERE claim_uid IS NOT NULL)" + CASE_CREDITOR
        )
        # A case can hold several judgments, for and against one party: who holds this one.
        parts.append(
            "SELECT h.claim_uid, p.raw_name FROM c_holder h"
            " JOIN c_party p ON p.party_id = h.holder_party_id"
        )
    if "w_cp" in tables:
        parts.append(
            "SELECT 'writ:' || cp.case_uid, p.raw_name FROM w_cp cp"  # noqa: S608 - fixed text
            " JOIN w_party p ON p.party_id = cp.party_id WHERE true"
            + CASE_CREDITOR.replace("c_cp", "w_cp")
        )
    return " UNION ALL ".join(parts)


def refuse(con: duckdb.DuckDBPyConnection) -> None:
    """Move the debtors named above out of `debtors` into `refused_debtors`."""
    tables = {r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    tables |= {r[0] for r in con.execute("SELECT view_name FROM duckdb_views()").fetchall()}
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE refused_debtors AS
        WITH own AS (
            SELECT DISTINCT d.instrument_uid, d.party_id
            FROM debtors d JOIN ({_creditors(tables)}) c ON c.uid = d.instrument_uid
            WHERE name_words(d.name_key) >= 2 AND name_key(c.raw_name) = d.name_key
              AND suffix_key(c.raw_name) = d.suffix_key
              AND NOT (d.party_kind IS NOT DISTINCT FROM 'person'
                       AND regexp_matches(upper(c.raw_name), '{COMPANY}')
                       AND NOT regexp_matches(upper(d.raw_name), '{COMPANY}'))
        ), named AS (
            SELECT DISTINCT d.instrument_uid, d.party_id, d.source_id, d.raw_name,
                   d.party_kind IS DISTINCT FROM 'person'
                   AND {is_public("d.raw_name")} AS government
            FROM debtors d WHERE d.raw_name IS NOT NULL
        )
        SELECT n.instrument_uid, n.party_id, n.source_id, n.raw_name,
               CASE WHEN n.government THEN 'government' ELSE 'own_creditor' END AS reason
        FROM named n LEFT JOIN own o USING (instrument_uid, party_id)
        WHERE n.government OR o.party_id IS NOT NULL
        """,  # noqa: S608 - fixed text
    )
    con.execute(
        "DELETE FROM debtors USING refused_debtors r"
        " WHERE r.instrument_uid = debtors.instrument_uid AND r.party_id = debtors.party_id"
    )


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Refused debtor rows by reason."""
    return dict(
        con.execute("SELECT reason, count(*) FROM refused_debtors GROUP BY 1 ORDER BY 1").fetchall()
    )
