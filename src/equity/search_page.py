"""What the private search page shows: the lookups behind equity.search_page_web, which draws
them. Fixed rules over the search index, read-only, no model.

What it says about identity (docs/search_page.md):
  - On a property: only papers and lists that print this parcel's number.
  - Same name: records under exactly the same name, each with the matcher's grade
    (equity.search.grade_pair). C is a lead, never proof.
  - A county whose index does not print parcel numbers can only be read by name; the page says so.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from typing import Any

import duckdb

from equity import address_lines as al
from equity import search
from equity.adapters.recorder_platform import support_or_medical_lien
from equity.forensic import HOLDS, OWES
from equity.geo import counties
from equity.search_index import DEBT_TYPES, by_key, not_restricted, restricted_sources

LOANS = ("MORTGAGE", "DEED_OF_TRUST", "LAND_CONTRACT", "ASSIGNMENT", "MODIFICATION")
MAX_NAMES = 40  # names on a results page, and with "show more"
MORE_NAMES = 500
MAX_LOTS = 200  # properties in one list
MAX_PARTIES = 100  # names at one address
MAX_PAPERS = 60  # papers of each kind on a name's page, newest first
MAX_GRADED = 150  # same-name debts graded on a parcel's page, newest first
MAX_SHOWN = 40  # of those, listed: the best grades first
MAX_LINKED = 30  # linked names of each kind
MAX_TIED = 2000  # properties read for who owns one with a name: more is a state or a bank
MAX_ON_LOT = 200  # papers listed on one property, newest first
MAX_QUERY = 200  # characters read of a question
GRADES = {
    "A": "Tied by the records",
    "B": "Likely the same: check",
    "C": "Same name only: a lead, not proof",
}
RULES = {
    "exact": "same name",
    "all_words": "every word you typed, and more",
    "typo": "one letter different",
    "initial": "an initial for a name",
    "nickname": "a nickname",
    "sounds_like": "sounds the same",
    "similar": "spelled much alike",
}


# -- questions ---------------------------------------------------------------------------------


def _rows(con: duckdb.DuckDBPyConnection, sql: str,
          params: Iterable[Any] = ()) -> list[dict[str, Any]]:  # fmt: skip
    cur = con.execute(sql, list(params))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def county_name(fips: str | None) -> str:
    """'54107' -> 'Wood County, WV'; anything else as it is."""
    c = _COUNTIES.get(str(fips or "")[:5])
    return f"{c.name}, {c.state}" if c else str(fips or "")


_COUNTIES = {c.fips5: c for c in counties()}


def printed_date(on: date | None) -> str:
    """A date as shown. No recorder is open on January 1: sources that print only a year are
    stored under that day, so it is shown as the year."""
    if on is None:
        return "no date"
    if on > datetime.now(UTC).date():
        return f"{on.isoformat()} (still to come, or a slip in the source)"
    return str(on.year) if (on.month, on.day) == (1, 1) else on.isoformat()


def kind_of(q: str) -> str:
    """What a question looks like: a parcel number (one run of five digits or more, or digits with
    dashes and spaces), an address (a house number and words, a PO box, a rural route, a grid
    address as Utah prints them: 455 S 1200 E), else a name."""
    said = q.strip().upper()
    route = r"(?:R\.? ?R|R\.? ?T|H\.? ?C|RTE|ROUTE|RURAL ROUTE|BOX)\.? *#?\d"
    house = r"\d+[A-Z]?(?:[-/ ]\d+/?\d*)? +.*[A-Z]{2}"
    grid = r"\d+[A-Z]? +[NSEW]\.? +\d+ *[NSEW]\b"
    if re.match(rf"{route}|P\.? ?O\.? *BOX\b|{grid}", said):
        return "address"
    if sum(c.isdigit() for c in said) >= 5 and (
        " " not in said or not re.search(r"[A-Z]{2}", said)
    ):
        return "parcel"
    return "address" if re.match(house, said) else "name"


# Printed types the shared rule misses (RELEASE OF JUD CHILD ADV, AFFIDAVIT OF SUPPORT).
_SUPPORT = re.compile(r"CHI?LD ?(?:SUP|ADV|S\b)|\bAFFIDAVIT OF SUPPORT\b", re.IGNORECASE)
# The kinds a court files such cases under, and cases about a child or a protective order.
_FAMILY = re.compile(
    r"(?<!TECHNICAL )(?<!TECH )(?<!CUSTOMER )\bSUPPORT\b|\b(UIFSA|URESA|PATERNITY|ALIMONY|JUVENILE|"
    r"CUSTODY|PFA|PROTECTION FROM ABUSE|PROTECTIVE ORDER|STALKING|CHILD ABUSE|PARENTAL RIGHTS|"
    r"ADOPTION|DEPENDENCY|DEPENDENT CHILD(REN)?|DOMESTIC (RELATIONS|VIOLENCE|ABUSE))\b",
    re.IGNORECASE)  # fmt: skip
_MEDICAL = re.compile(r"\b(MEDICAL|HOSPITAL|HEALTH ?CARE|NURSING)\b", re.IGNORECASE)
# A claim against a doctor or a maker, which is not a bill (MLP: Lackawanna's code).
_AGAINST = re.compile(r"(?<!NOT )(?<!NON-)MALPRACTICE|(PROFESSIONAL|PRODUCTS?) LIABILITY|\bMLP\b",
                      re.IGNORECASE)  # fmt: skip


def private_suit(case_type: str | None, nature: str | None) -> bool:
    """Whether a court case is one nobody is found through. Its two printed kinds are read as one:
    a court can file "Civil: Professional Liability" and say "Medical" beside it."""
    said = " / ".join(filter(None, (case_type, nature)))
    if _FAMILY.search(said) or _SUPPORT.search(said):
        return True
    bill = _MEDICAL.search(said) or any(
        support_or_medical_lien(t) for t in (case_type, nature) if t
    )
    return bool(bill) and not _AGAINST.search(said)


def ready(con: duckdb.DuckDBPyConnection) -> None:
    """Child-support and hospital / medical liens stay stored and out of searches (owner,
    2026-12-31). Five lists of this connection's own, made once: `_books`, the sources that are
    a county's record book (a recorder index, or any source with mortgages in it); `_private_docs`,
    those papers in the record books, and `_private_cases`, such court cases, told by the
    type the county or the court prints; `_valued`; and `_private_who`, the party records named
    on them and on nothing else. Nobody is found through one, and a property lists the paper
    without its names."""
    try:
        con.execute("SELECT 1 FROM _private_who LIMIT 0")
        return
    except duckdb.CatalogException:
        pass
    con.execute("""CREATE TEMP TABLE IF NOT EXISTS _books AS
        SELECT DISTINCT source_id FROM instruments
        WHERE contains(source_id, 'recorder') OR doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')""")
    printed = con.execute("""SELECT DISTINCT doc_type_raw FROM instruments
        SEMI JOIN _books USING (source_id) WHERE doc_type_raw IS NOT NULL""").fetchall()
    kinds = [t for (t,) in printed if support_or_medical_lien(t) or _SUPPORT.search(t)]
    con.execute("""CREATE TEMP TABLE _private_docs AS
        SELECT DISTINCT source_id, instrument_uid FROM instruments
        SEMI JOIN _books USING (source_id) WHERE list_contains(?::VARCHAR[], doc_type_raw)""",
                [kinds])  # fmt: skip
    # An index built since equity.restricted_docs lists more: a release that cites only such a
    # lien, a kind a county's own codes name, and those among a state's filings.
    if con.execute("SELECT 1 FROM duckdb_tables() WHERE table_name = 'restricted_documents'"
                   ).fetchone():  # fmt: skip
        con.execute("""INSERT INTO _private_docs SELECT DISTINCT source_id, instrument_uid
            FROM restricted_documents ANTI JOIN _private_docs USING (source_id, instrument_uid)""")
    suits = [(t or "", n or "") for t, n in con.execute(
        "SELECT DISTINCT case_type, nature_of_suit FROM cases").fetchall()
        if private_suit(t, n)]  # fmt: skip
    con.execute("""CREATE TEMP TABLE _private_cases AS
        SELECT DISTINCT source_id, case_uid FROM cases
        SEMI JOIN (SELECT unnest(?::VARCHAR[]) AS t, unnest(?::VARCHAR[]) AS n) k
        ON coalesce(case_type, '') = k.t AND coalesce(nature_of_suit, '') = k.n""",
                [[t for t, _n in suits], [n for _t, n in suits]])  # fmt: skip
    # A county can list values apart from its roll: the numbers only such a list prints.
    con.execute("""CREATE OR REPLACE TEMP TABLE _valued AS
        SELECT DISTINCT parcel_uid FROM parcel_values
        WHERE source_id NOT IN (SELECT DISTINCT source_id FROM parcels)
          AND coalesce(appraised_total, assessed_value) IS NOT NULL""")
    con.execute("DELETE FROM _valued WHERE parcel_uid IN (SELECT parcel_uid FROM parcels)")
    # First the few names on such a paper or case, then each place they may also stand: read whole,
    # the owners of a large state do not fit in memory.
    con.execute("""CREATE OR REPLACE TEMP TABLE _named_there AS
        SELECT DISTINCT source_id, party_id FROM instrument_parties
        SEMI JOIN _private_docs USING (source_id, instrument_uid)
        UNION SELECT DISTINCT source_id, party_id FROM case_parties
        SEMI JOIN _private_cases USING (source_id, case_uid)
        UNION SELECT DISTINCT o.source_id, o.party_id FROM judgment_obligors o
        JOIN judgment_ids j USING (source_id, judgment_uid)
        SEMI JOIN _private_cases p ON p.source_id = j.source_id AND p.case_uid = j.case_uid""")
    con.execute("""CREATE TEMP TABLE _private_who AS
        WITH elsewhere AS (
            SELECT source_id, party_id FROM owners
            SEMI JOIN _named_there USING (source_id, party_id)
            UNION SELECT source_id, party_id FROM (
                SELECT source_id, party_id, instrument_uid FROM instrument_parties
                SEMI JOIN _named_there USING (source_id, party_id))
            ANTI JOIN _private_docs USING (source_id, instrument_uid)
            UNION SELECT source_id, party_id FROM (
                SELECT source_id, party_id, case_uid FROM case_parties
                SEMI JOIN _named_there USING (source_id, party_id))
            ANTI JOIN _private_cases USING (source_id, case_uid)
            UNION SELECT o.source_id, o.party_id FROM (
                SELECT source_id, party_id, judgment_uid FROM judgment_obligors
                SEMI JOIN _named_there USING (source_id, party_id)) o
            LEFT JOIN judgment_ids j USING (source_id, judgment_uid)
            ANTI JOIN _private_cases p ON p.source_id = j.source_id AND p.case_uid = j.case_uid)
        SELECT * FROM _named_there ANTI JOIN elsewhere USING (source_id, party_id)""")


def open_names(alias: str = "") -> str:
    """The condition every name lookup carries: no restricted source, nobody named only on a
    child-support or medical lien (ready)."""
    a = f"{alias}." if alias else ""
    listed = f"({a}source_id, {a}party_id) IN (SELECT (source_id, party_id) FROM _private_who)"  # noqa: S608
    return f"{not_restricted(f'{a}source_id')} AND NOT ({listed})"


OPEN_CASE = "(source_id, case_uid) NOT IN (SELECT (source_id, case_uid) FROM _private_cases)"
OPEN_DOC = (
    "(source_id, instrument_uid) NOT IN (SELECT (source_id, instrument_uid) FROM _private_docs)"
)


class Hidden:
    """The private do-not-show list (equity.suppression), read once for a question."""

    def __init__(self) -> None:
        self.keys = search.suppression_keys()

    def __call__(self, name: Any) -> bool:
        """Whether the record names someone listed, alone or with others ("SMITH A & B")."""
        if not self.keys:
            return False
        raw = str(name or "")
        each = (" ".join(words) for words in search._people(raw))
        return any(search.suppressed(x, self.keys) for x in (raw, *each))

    def line(self, street: str) -> str:
        """An address line without the listed person the mail goes through ("C O A NAME 12 ELM")."""
        if self.keys and (care := _CARE_OF.match(street)):
            words = street[care.end() :].strip(" :/")
            who = re.split(r"\d|\b(?:P\.? ?O\.?|RR|HC|RT|BOX)\b", words, maxsplit=1)[0]
            if self(who):
                return " ".join((WITHHELD, words[len(who) :])).strip()
        return street

    def shown(self, name: Any) -> str:
        return WITHHELD if self(name) else str(name or "")


WITHHELD = "(name on the do-not-show list)"
CLOSED = "(name withheld: restricted source)"
_CARE_OF = re.compile(r"^(?:C ?/? ?O|%|ATTN)\b", re.IGNORECASE)


def parcels_like(con: duckdb.DuckDBPyConnection, q: str,
                 county: str | None = None) -> list[str]:  # fmt: skip
    """Parcels whose number is the one typed: as the index or the county prints it, with or
    without dashes, spaces and West Virginia's two-digit county number in front. Numbers only a
    paper, a tax list or a list of values prints count too. A typed number is never completed or
    guessed at. The same number is used in many counties, so there can be many answers."""
    bare = re.sub(r"[^0-9A-Z]", "", q.upper())
    if not bare:
        return []
    wv = f"54{2 * int(bare[:2]) - 1:03d}{bare[2:]}" if re.match(r"(?!00)\d\d.", bare) else bare
    # Only a number stored with a dash, a space or small letters is spelled out, and only when it
    # holds the digits typed, in order (`near`): spelling out is slow, and a state can print
    # dashes in every number (Indiana, 25 million of them).
    near = {k: "%" + "%".join(c if c.isdigit() else "_" for c in v) + "%"
            for k, v in (("n_bare", bare), ("n_lot", bare[5:]), ("n_wv", wv[5:]))}  # fmt: skip
    rows = con.execute("""
        WITH printed AS (
            SELECT parcel_uid, parcel_uid[7:] AS lot FROM parcels
            UNION ALL SELECT parcel_uid, parid_raw FROM parcels WHERE parid_raw <> parcel_uid[7:]
            UNION ALL SELECT parcel_uid, parcel_uid[7:] FROM instrument_parcels
            UNION ALL SELECT parcel_uid, parcel_uid[7:] FROM tax_delinquencies
            UNION ALL SELECT parcel_uid, parcel_uid[7:] FROM _valued),
        spelled AS (
            SELECT parcel_uid, CASE WHEN regexp_matches(lot, '[^0-9A-Z]')
                THEN regexp_replace(upper(lot), '[^0-9A-Z]', '', 'g') ELSE lot END AS lot
            FROM printed WHERE ($county IS NULL OR parcel_uid[1:5] = $county)
              AND (lot LIKE $n_bare OR (parcel_uid[1:5] = $bare[1:5] AND lot LIKE $n_lot)
                   OR (parcel_uid[1:5] = $wv[1:5] AND lot LIKE $n_wv)))
        SELECT DISTINCT parcel_uid FROM spelled
        WHERE lot = $bare OR (lot = $bare[6:] AND parcel_uid[1:5] = $bare[1:5])
           OR (lot = $wv[6:] AND parcel_uid[1:5] = $wv[1:5])
        ORDER BY parcel_uid""",
                       {"bare": bare, "wv": wv, "county": county, **near}).fetchall()  # fmt: skip
    return [str(r[0]) for r in rows]


def owners_of(con: duckdb.DuckDBPyConnection, uids: list[str]) -> list[dict[str, Any]]:
    """The owner records of these parcels with their names, a restricted source's withheld."""
    sql = """SELECT parcel_uid, source_id, party_id, max(observed_on) AS observed_on
             FROM owners WHERE list_contains(?, parcel_uid) GROUP BY ALL"""
    closed = restricted_sources()
    return [{**o, "raw_name": CLOSED, "name_key": None, "address_id": None}
            if o["source_id"] in closed else o
            for o in _with_names(con, _rows(con, sql, [uids]))]  # fmt: skip


def _with_names(con: duckdb.DuckDBPyConnection,
                rows: list[dict[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    """The rows whose party has a name, with it, by name. Names are looked up by party id: a join
    reads them all."""
    who = {(n["source_id"], n["party_id"]): n for n in search._named(
        con, {(r["source_id"], r["party_id"]) for r in rows},
        "source_id, party_id, raw_name, name_key, name_flag, address_id")}  # fmt: skip
    out = [{**r, **who[k]} for r in rows if (k := (r["source_id"], r["party_id"])) in who]
    return sorted(out, key=lambda r: (str(r["raw_name"]), str(r["source_id"]), str(r["party_id"])))


def brief(con: duckdb.DuckDBPyConnection, uids: list[str], hidden: Hidden) -> list[dict[str, Any]]:
    """One line per parcel: address, value with its year, owners' printed names, and whether the
    roll lists it (`on_roll`). A state and a county can each have a roll, a
    year apart, so neither is pieced together from two: the address is the fullest one roll prints
    (one with a house number first),
    the value one row's own, of the newest year that prints any. `other_values`: what another list
    gives for that same year."""
    if not uids:
        return []
    rows = _rows(con, """
        WITH roll AS (
            SELECT p.parcel_uid, true AS listed,
                   arg_max({'line1': a.line1, 'city': a.city, 'zip5': a.zip5},
                       (regexp_matches(coalesce(a.line1, ''), '^[1-9]')::INT * 8
                        + (a.line1 IS NOT NULL)::INT * 4 + (a.zip5 IS NOT NULL)::INT * 2
                        + (a.city IS NOT NULL)::INT, p.source_id, a.address_id)) AS place
            FROM parcels p LEFT JOIN addresses a ON a.address_id = p.situs_address_id
            WHERE list_contains(?, p.parcel_uid) GROUP BY 1),
        worth AS (  -- a county can print its values apart from its list of properties
            SELECT parcel_uid, list({'market': appraised_total, 'taxed': assessed_value,
                                     'year': tax_year, 'source': source_id}
                       ORDER BY appraised_total IS NULL, source_id DESC,
                                appraised_total DESC NULLS LAST, assessed_value DESC) AS value
            FROM (SELECT * FROM parcel_values WHERE list_contains(?, parcel_uid)
                    AND coalesce(appraised_total, assessed_value) IS NOT NULL
                  QUALIFY coalesce(tax_year, 0)
                          = max(coalesce(tax_year, 0)) OVER (PARTITION BY parcel_uid))
            GROUP BY 1)
        SELECT parcel_uid, listed IS NOT NULL AS on_roll, place, value
        FROM roll FULL JOIN worth USING (parcel_uid)""",
                 [uids, uids])  # fmt: skip
    owners: dict[str, list[str]] = defaultdict(list)
    for o in owners_of(con, uids):
        name = hidden.shown(o["raw_name"])
        if name not in owners[o["parcel_uid"]]:
            owners[o["parcel_uid"]].append(name)
    for r in rows:
        v, *more = r.pop("value") or [{}]
        kind = "taxed" if v.get("market") is None else "market"
        r.update(r.pop("place") or dict.fromkeys(("line1", "city", "zip5")))
        r.update(tax_year=v.get("year"), appraised_total=v.get("market"),
                 assessed_value=v.get("taxed"), value_source=v.get("source"),
                 other_values=[x[kind] for x in more if x[kind] is not None])  # fmt: skip
    known = {r["parcel_uid"]: r for r in rows}
    return [{**known.get(u, {"parcel_uid": u, "on_roll": False, "value_source": None}),
             "owners": owners.get(u, [])} for u in uids]  # fmt: skip


def lots(con: duckdb.DuckDBPyConnection, uids: list[str], hidden: Hidden) -> dict[str, Any]:
    """A list of parcels: the first MAX_LOTS drawn, and how many there are."""
    return {"rows": brief(con, uids[:MAX_LOTS], hidden), "total": len(uids)}


def holding(con: duckdb.DuckDBPyConnection, key: str, county: str | None) -> list[str]:
    """Every name_key that holds each word of `key`, in the county asked for."""
    words = key.split(" ")
    here = """AND name_key IN (SELECT name_key FROM names WHERE left(jurisdiction, 5) = ?)
           """ if county else ""  # fmt: skip
    return [str(r[0]) for r in con.execute(f"""
        SELECT name_key FROM name_words WHERE list_contains(?, word) {here}
        GROUP BY 1 HAVING count(DISTINCT word) = ? ORDER BY 1""",  # noqa: S608
        [words, *([county] if county else []), len(words)]).fetchall()]  # fmt: skip


def people(con: duckdb.DuckDBPyConnection, name: str, county: str | None = None,
           limit: int = MAX_NAMES, hidden: Hidden | None = None) -> dict[str, Any]:  # fmt: skip
    """The names that answer `name`, best first, each with what is recorded under exactly those
    name words: properties, debts, loans and papers, by county. One line can be several people.
    `more`: how many others fit and are not listed; `unread`: how many others hold every word
    typed and were not scored (search.matches keeps the best MAX_KEYS of the whole index, so with
    a county its names are scored here as well)."""
    none = {"names": [], "more": 0, "unread": 0, "kept_back": 0}
    ready(con)
    hidden = hidden or Hidden()
    key = search.query_key(con, name)
    if not key:
        return none
    found = search.matches(con, name, key)
    every = holding(con, key, county)
    if county:
        rest = [k for k in every if k not in found][: 4 * search.MAX_KEYS]
        for i in range(0, len(rest), search.MAX_KEYS):
            for k, rule, sim, score in search.rank(con, key, rest[i : i + search.MAX_KEYS]):
                found[str(k)] = [search.Match(str(rule), float(score), float(sim or 0))]
    if not found:
        return none
    here = "AND left(jurisdiction, 5) = ?" if county else ""
    rows = _rows(con, f"""
        SELECT name_key, any_value(party_kind) AS kind, count(*) AS records,
               min(raw_name) AS raw_name, bool_and(name_flag IS NOT NULL) AS flagged,
               list(DISTINCT raw_name ORDER BY raw_name)[1:50] AS printed,
               list(DISTINCT coalesce(name_suffix(raw_name), '')) AS endings
        FROM names WHERE list_contains(?, name_key) {here} {open_names()}
        GROUP BY 1""", [list(found), *([county] if county else [])])  # noqa: S608  # fmt: skip
    out: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    kept_back = 0
    for r in rows:
        ms = [m for raw in r["printed"]
              if (m := search.best(found[r["name_key"]], raw, r["kind"]))]  # fmt: skip
        if not ms:
            continue
        if any(map(hidden, r["printed"])):
            kept_back += 1
            continue
        m = max(ms, key=lambda x: (x.score, x.sim))
        order = (-m.score, r["flagged"], -m.sim, r["raw_name"])
        out.append((order, {**r, "rule": m.rule, "endings": endings(r["endings"])}))
    out.sort(key=lambda x: x[0])
    names = [r for _o, r in out[:limit]]
    counts = tally(con, [r["name_key"] for r in names], county)
    for r in names:
        r.update(counts[r["name_key"]])
    rest = [k for k in every if k not in found]
    unread = con.execute(f"""SELECT count(DISTINCT name_key) FROM names
        WHERE list_contains(?, name_key) {here} {open_names()}""",  # noqa: S608
        [rest, *([county] if county else [])]).fetchone() if rest else None  # fmt: skip
    return {"names": names, "more": len(out) - len(names), "unread": unread[0] if unread else 0,
            "kept_back": kept_back}  # fmt: skip


def endings(found: Iterable[str]) -> list[str]:
    """JR, SR, II... when one line of name words holds records that differ in them; name_key
    leaves them out, so a father and a son share a line."""
    seen = set(found)
    return sorted(seen - {""}) if len(seen) > 1 else []


def tally(
    con: duckdb.DuckDBPyConnection, keys: list[str], county: str | None = None
) -> dict[str, dict[str, Any]]:
    """Under each name_key: properties owned; debt papers it is on the owing side of, how many of
    those are paid off, and debt papers that do not print its side; loans it took; all papers;
    court judgments against it, how many of those the court calls satisfied or vacated, and
    how many name it without saying who owes; counties."""
    zero = (
        "properties",
        "debts",
        "paid",
        "unsided",
        "loans",
        "papers",
        "judged",
        "ended",
        "unsaid",
    )
    out: dict[str, dict[str, Any]] = {k: dict.fromkeys(zero, 0) | {"counties": []} for k in keys}
    if not keys:
        return out
    here = "AND left(jurisdiction, 5) = ?" if county else ""
    params: list[Any] = [keys, *([county] if county else [])]
    who = f"""WITH who AS (SELECT source_id, party_id, name_key, left(jurisdiction, 5) AS fips
              FROM names WHERE list_contains(?, name_key) {here}
              {open_names()})"""  # noqa: S608
    for k, n in con.execute(f"""{who}
        SELECT w.name_key, count(DISTINCT o.parcel_uid)
        FROM owners o JOIN who w USING (source_id, party_id) GROUP BY 1""",  # noqa: S608
                            params).fetchall():  # fmt: skip
        out[str(k)]["properties"] = int(n)
    for row in _rows(con, f"""{who}, papers AS (
            SELECT w.name_key, source_id, instrument_uid, list(DISTINCT ip.role) AS roles
            FROM instrument_parties ip JOIN who w USING (source_id, party_id)
            WHERE {OPEN_DOC} GROUP BY ALL),
        sided AS (
            SELECT DISTINCT p.name_key, i.source_id, i.instrument_uid, i.doc_type_raw,
                   i.doc_type IN {DEBT_TYPES} AS debt,
                   i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
                       AND list_has_any(p.roles, {[*OWES, "grantor"]}) AS loan,
                   list_has_any(p.roles, {list(OWES)}) AS owes,
                   list_has_any(p.roles, {list(HOLDS)}) AS holds
            FROM papers p JOIN instruments i USING (source_id, instrument_uid)),
        paid AS (SELECT DISTINCT source_id, to_uid AS instrument_uid, true AS cited
                 FROM instrument_refs WHERE ref_type IN ('releases', 'satisfies_judgment'))
        SELECT name_key, count(*) FILTER (debt AND owes) AS debts,
               count(*) FILTER (debt AND owes AND
                   (cited OR ends_with(doc_type_raw, '(satisfied)'))) AS paid,
               count(*) FILTER (debt AND NOT owes AND NOT holds) AS unsided,
               count(*) FILTER (loan) AS loans, count(*) AS papers
        FROM sided LEFT JOIN paid USING (source_id, instrument_uid) GROUP BY 1""",  # noqa: S608
                     params):  # fmt: skip
        out[str(row.pop("name_key"))].update(row)
    for k, n, over, unsaid in con.execute(f"""{who}, {_COURT}
        SELECT name_key, count(*) FILTER (side = 'against'),
               count(*) FILTER (side = 'against' AND ended IN ('satisfied', 'vacated')),
               count(*) FILTER (side = 'unsaid')
        FROM sided GROUP BY 1""", params).fetchall():  # noqa: S608  # fmt: skip
        out[str(k)].update(judged=int(n), ended=int(over), unsaid=int(unsaid))
    seen = f"{who} SELECT name_key, list(DISTINCT fips ORDER BY fips) FROM who GROUP BY 1"  # noqa: S608
    for k, fips in con.execute(seen, params).fetchall():
        out[str(k)]["counties"] = [f for f in fips if f]
    return out


# The judgments that name a `who` (source_id, party_id, name_key), one row each (a source can store
# one twice), and the side the name is on:
#   against  the court's list of who owes it has the name; or there is no list and the source
#            files the name as the debtor
#   won      the name is the creditor, or the plaintiff where the source says who the debtor is
#   other    the source says someone else owes it
#   unsaid   plaintiff and defendant and no more: the source does not say who won or who owes
#            (equity.matching.resolve calls these "cant_tell")
# ended: the last word on it, when that word is satisfied or vacated. A later revival undoes it.
_COURT = f"""named AS (
            SELECT DISTINCT w.name_key, source_id, judgment_uid
            FROM judgment_obligors JOIN who w USING (source_id, party_id)),
        roles AS (
            SELECT w.name_key, source_id, case_uid, list(DISTINCT cp.role ORDER BY cp.role) AS roles
            FROM case_parties cp JOIN who w USING (source_id, party_id)
            WHERE {OPEN_CASE} GROUP BY ALL),
        held AS (
            SELECT name_key, source_id, case_uid, j.judgment_uid, r.roles
            FROM roles r JOIN judgment_ids j USING (source_id, case_uid)
            UNION SELECT n.name_key, source_id, j.case_uid, judgment_uid, r.roles
            FROM named n JOIN judgment_ids j USING (source_id, judgment_uid)
            LEFT JOIN roles r USING (name_key, source_id, case_uid) WHERE {OPEN_CASE}),
        listed AS (SELECT DISTINCT source_id, judgment_uid, true AS listed
                   FROM judgment_obligors SEMI JOIN held USING (source_id, judgment_uid)),
        printed AS (SELECT DISTINCT source_id, case_uid, true AS debtor_named FROM case_parties
                    SEMI JOIN held USING (source_id, case_uid)
                    WHERE role IN ('debtor', 'borrower')),
        said AS (
            SELECT source_id, judgment_uid,
                   arg_max(event, (coalesce(event_date, DATE '0001-01-01'), event)) AS ended,
                   max(event_date) AS ended_on
            FROM judgment_events SEMI JOIN held USING (source_id, judgment_uid)
            WHERE event IN ('satisfied', 'vacated', 'revived', 'renewed') GROUP BY 1, 2),
        sided AS (
            SELECT name_key, source_id, judgment_uid, min(case_uid) AS case_uid,
                   any_value(CASE WHEN ended IN ('satisfied', 'vacated') THEN ended END) AS ended,
                   any_value(CASE WHEN ended IN ('satisfied', 'vacated') THEN ended_on END)
                       AS ended_on, flatten(list(roles)) AS roles,
                   CASE WHEN bool_or(own) THEN 'against'
                        WHEN NOT coalesce(bool_or(listed), false) AND list_has_any(
                             flatten(list(roles)), ['debtor', 'borrower']) THEN 'against'
                        WHEN list_has_any(flatten(list(roles)), ['creditor', 'lender'])
                             OR (bool_or(listed OR debtor_named)
                                 AND list_contains(flatten(list(roles)), 'plaintiff')) THEN 'won'
                        WHEN bool_or(listed OR debtor_named) THEN 'other'
                        ELSE 'unsaid' END AS side
            FROM held LEFT JOIN (SELECT *, true AS own FROM named)
                     USING (name_key, source_id, judgment_uid)
            LEFT JOIN listed USING (source_id, judgment_uid)
            LEFT JOIN printed USING (source_id, case_uid)
            LEFT JOIN said USING (source_id, judgment_uid) GROUP BY 1, 2, 3)"""  # noqa: S608


def judged(con: duckdb.DuckDBPyConnection, places: Mapping[tuple[str, str], str | None],
           hidden: Hidden) -> tuple[list[dict[str, Any]], dict[str, int]]:  # fmt: skip
    """Court judgments naming these party records, one row each, and their cases with none held:
    the newest MAX_PAPERS of each kind, and how many of each kind. `group` is the side (_COURT),
    or "case" with no judgment. `sums`: the amounts printed, more than one when the source stores
    the judgment twice with different ones. `ended`: the court's own word that it is satisfied or
    vacated; a court that prints none leaves it empty, which does not make the judgment open."""
    params = [[s for s, _p in places], [p for _s, p in places]]
    if not any(con.execute(f"""SELECT 1 FROM {t} WHERE list_contains(?, party_id)
                               LIMIT 1""", params[1:]).fetchone()  # noqa: S608
               for t in ("case_parties", "judgment_obligors")):  # fmt: skip
        return [], {}  # most names are in no court: the long query is for those that are
    keep = _rows(con, f"""
        WITH who AS (SELECT unnest(?) AS source_id, unnest(?) AS party_id, 'me' AS name_key),
        {_COURT},
        picked AS (
            SELECT source_id, case_uid, judgment_uid, side AS "group", ended, ended_on
            FROM sided
            UNION ALL SELECT source_id, case_uid, NULL, 'case', NULL, NULL FROM roles
            ANTI JOIN judgment_ids USING (source_id, case_uid)),
        days AS (
            SELECT source_id, judgment_uid, max(entered_on) AS entered_on,
                   list(DISTINCT principal ORDER BY principal) AS principals
            FROM judgment_ids SEMI JOIN picked USING (source_id, judgment_uid) GROUP BY 1, 2),
        terms AS (
            SELECT source_id, judgment_uid,
                   list(DISTINCT {{'principal': principal, 'interest': interest, 'costs': costs}})
                       AS sums
            FROM judgment_terms SEMI JOIN picked USING (source_id, judgment_uid) GROUP BY 1, 2),
        suit AS (
            SELECT source_id, case_uid, min(filed_on) AS filed_on, max(closed_on) AS closed_on,
                   string_agg(DISTINCT case_number, '; ' ORDER BY case_number) AS case_number,
                   min(case_type) AS case_type,
                   min(nature_of_suit) AS nature_of_suit,
                   string_agg(DISTINCT status, '; ' ORDER BY status) AS status
            FROM cases SEMI JOIN picked USING (source_id, case_uid) GROUP BY 1, 2)
        SELECT picked.*, entered_on, principals, sums, filed_on, closed_on, case_number, case_type,
               nature_of_suit, status, count(*) OVER (PARTITION BY "group") AS n
        FROM picked LEFT JOIN days USING (source_id, judgment_uid)
        LEFT JOIN terms USING (source_id, judgment_uid) LEFT JOIN suit USING (source_id, case_uid)
        QUALIFY row_number() OVER (PARTITION BY "group" ORDER BY
            coalesce(entered_on, filed_on) DESC NULLS LAST, case_uid, judgment_uid) <= {MAX_PAPERS}
        ORDER BY coalesce(entered_on, filed_on) DESC NULLS LAST, case_uid, judgment_uid""",  # noqa: S608
                 params)  # fmt: skip
    counts = {str(r["group"]): int(r.pop("n")) for r in keep}
    uids = list({r["case_uid"] for r in keep})
    sides: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    on_it = """SELECT DISTINCT source_id, case_uid, party_id, role
               FROM case_parties WHERE list_contains(?, case_uid)"""
    for p in sorted(_with_names(con, _rows(con, on_it, [uids])) if uids else [],
                    key=lambda p: str(p["role"])):  # fmt: skip
        line = (p["source_id"], p["case_uid"], p["role"], p["raw_name"])
        if line in seen:
            continue
        seen.add(line)
        if hidden(p["raw_name"]):
            p.update(raw_name=WITHHELD, name_key=None)
        sides[(p["source_id"], p["case_uid"])].append(p)
    for r in keep:
        r["parties"] = sides[(r["source_id"], r["case_uid"])]
        whole = [
            dict.fromkeys(("interest", "costs")) | {"principal": x} for x in r["principals"] or []
        ]
        given = r.pop("sums") or []
        for x in given:
            if x["principal"] is None and len(whole) == 1:
                x["principal"] = whole[0]["principal"]
        said = {x["principal"] for x in given}
        given += [x for x in whole if x["principal"] not in said]
        r["sums"] = sorted(given, key=lambda x: [x[k] or 0 for k in ("principal", "costs")])
        del r["principals"]
        r["fips"] = next((places[(p["source_id"], p["party_id"])] for p in r["parties"]
                          if places.get((p["source_id"], p["party_id"]))), None)  # fmt: skip
    return keep, counts


def find(con: duckdb.DuckDBPyConnection, q: str, how: str = "auto", county: str | None = None,
         limit: int = MAX_NAMES) -> dict[str, Any]:  # fmt: skip
    """The answer to one question. `how`: name, address or parcel; auto reads it off the question
    (kind_of) and, when that finds nothing, tries the other two (84 LUMBER starts like a house
    number). The county is applied before any list is cut."""
    q = " ".join("".join(c if c.isprintable() else " " for c in q).split())[:MAX_QUERY]
    kind = how if how in ("name", "address", "parcel") else kind_of(q)
    none = {"rows": [], "total": 0}
    ready(con)
    out: dict[str, Any] = {"q": q, "kind": kind, "parcels": none, "mailed": none, "parties": none,
                           "cited": none, "names": [], "more": 0, "unread": 0,
                           "kept_back": 0}  # fmt: skip
    out["notes"] = []
    if not q:
        return out
    hidden = Hidden()
    tries = [kind, *(k for k in ("name", "address", "parcel") if k != kind and how == "auto")]
    for k in tries:
        if k == "parcel":
            got: dict[str, Any] = {"parcels": lots(con, parcels_like(con, q, county), hidden)}
        elif k == "address":
            got = at_address(con, q, county, hidden)
        else:
            got = people(con, q, county, limit, hidden)
        if any(v["total"] if isinstance(v, dict) else k != "notes" and v
               for k, v in got.items()):  # fmt: skip
            out |= got
            if k != kind:
                out["kind"] = k
                out["notes"] = [f"No {kind} matches. This is what fits it as a {k}.",
                                *out["notes"]]  # fmt: skip
            break
    return out


def at_address(con: duckdb.DuckDBPyConnection, q: str, county: str | None,
               hidden: Hidden) -> dict[str, Any]:  # fmt: skip
    """The properties at this address, the names recorded at it, and the properties whose owner
    gets mail there. Counted whole, then cut for showing."""
    got = search.address_search(con, q, limit=EVERY)
    here = list(dict.fromkeys(str(p["parcel_uid"]) for p in got["parcels"]
                              if county in (None, p["parcel_uid"][:5])))  # fmt: skip
    parties = {str(p["ref"]): p for p in got["parties"]}
    unsplit = {str(p["ref"]): p for p in unsplit_at(con, q)}
    parties = unsplit | parties
    gone = con.execute("SELECT source_id || ':' || party_id FROM _private_who").fetchall()
    parties = {r: p for r, p in parties.items() if r not in {str(x) for (x,) in gone}}
    if county and parties:
        inside = {str(r[0]) for r in con.execute("""
            SELECT source_id || ':' || party_id AS ref FROM names
            WHERE left(jurisdiction, 5) = ? AND list_contains(?, source_id || ':' || party_id)""",
                                                 [county, list(parties)]).fetchall()}  # fmt: skip
        parties = {r: p for r, p in parties.items() if r in inside}
    spots = [x for x, p in parties.items() if p["raw_name"] == CITED]
    cited = cited_papers(con, [(x.split(":", 1)[0], x.split(":", 1)[1]) for x in spots], hidden)
    parties = {x: p for x, p in parties.items() if p["raw_name"] != CITED}
    mailed = [u for u in owned_by(con, list(parties)) if u not in set(here)
              and county in (None, u[:5])]  # fmt: skip
    # one line per name: a roll repeats an owner for each property
    named: dict[tuple[str, str], dict[str, Any]] = {}
    for p in sorted(parties.values(), key=lambda p: (str(p["raw_name"]), str(p["ref"]))):
        named.setdefault((hidden.shown(p["raw_name"]), hidden.line(street_of(p))), p)
    rows = [{**p, "raw_name": n, "line1": at} for (n, at), p in named.items()]
    # address_search says a unit is not held; unsplit_at may have found it
    notes = [str(n["building"]) for n in got.get("notes", []) if "building" in n and not unsplit]
    return {
        "parcels": lots(con, here, hidden),
        "mailed": lots(con, mailed, hidden),
        "parties": {"rows": rows[:MAX_PARTIES], "total": len(rows)},
        "cited": cited,
        "notes": notes,
    }


EVERY = 100_000  # more records than one address holds


def street_of(r: Mapping[str, Any]) -> str:
    """The street line without the city, state and ZIP some rolls print again at its end
    ("8 MAIN ST TESTVILLE WV 26199"), when they are the record's own."""
    line = str(r.get("line1") or "")
    if not (r.get("city") and r.get("zip5")):
        return line
    town = r"[\s,]+".join(re.escape(w) for w in str(r["city"]).split())
    state = r.get("state") or "[A-Z]{2}"
    end = rf"(?:^|[\s,]+){town}[\s,]+{state}[\s,]+{r['zip5']}(?:[\s-]*\d{{4}})?\s*$"
    return re.sub(end, "", line, flags=re.IGNORECASE)


def mail_of(a: Mapping[str, Any] | None, hidden: Hidden) -> str:
    """An address row on one line."""
    return search._addr_text({**a, "line1": hidden.line(street_of(a))}) if a else ""


def _streets(line: str) -> set[str]:
    """The street a record's line names, in one spelling (address_lines.canon): the whole line,
    and for a care-of line ("C O A NAME 12 ELM ST") what follows from each number or PO box."""
    whole = al.canon(line)
    out = {whole}
    if _CARE_OF.match(line):
        toks = whole.split(" ")
        out |= {" ".join(toks[i:]) for i in range(1, len(toks) - 1)
                if toks[i][0].isdigit() or toks[i : i + 2] == ["PO", "BOX"]}  # fmt: skip
    return out


_CANADA = re.compile(
    r"(.+?)\s*,\s*([^,]+?)[\s,]+(AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT)\b"
    r"[\s,]*(?:[A-Z]\d[A-Z]\s?\d[A-Z]\d)?[\s,]*(?:CANADA)?", re.I)  # fmt: skip


def in_canada(q: str) -> list[al.Reading]:
    """A typed Canadian address ("12 Elm St, Testville, AB T0T 0T0"): address_lines.read knows
    the states only, and many an owner of Arizona property gets mail in Canada."""
    m = _CANADA.fullmatch(q.strip())
    return [al.Reading(m[1], m[2], m[3].upper())] if m else []


def unsplit_at(con: duckdb.DuckDBPyConnection, q: str) -> list[dict[str, Any]]:
    """Names at this address where the record's street line also holds its city, state and ZIP
    (street_of) or the person the mail goes through (_streets), and names at an address in Canada.
    address_search looks a street up by its whole line, so it does not find them. The street must
    be the one asked for, and any city, state or ZIP asked for the record's."""
    want: dict[str, list[al.Reading]] = defaultdict(list)
    keys: list[str] = []
    for x in (al.Reading(q), *al.read(q), *in_canada(q)):
        want[al.canon(x.street)].append(x)
        keys += [k for k in al.keys(x.street) if " " in k]
    starts = sorted({(k.split(" ")[0] if k[0].isdigit() else k) + " " for k in keys})
    if not starts:
        return []
    near = " OR ".join("starts_with(street_key, ?)" for _ in starts)
    inside = " OR ".join("contains(street_key, ?)" for _ in starts)
    ids = []
    for a in _rows(con, f"""
        SELECT address_id, line1, city, state, zip5 FROM addresses
        WHERE {near} OR (regexp_matches(street_key, '^(C ?O|ATTN) ') AND ({inside}))""",  # noqa: S608
                   [*starts, *(f" {k}" for k in starts)]):  # fmt: skip
        if any(
            (not x.zip5 or x.zip5 == a["zip5"]) and (not x.state or x.state == a["state"])
            and (not x.city or bool(x.zip5 and x.sure)
                 or al.canon(x.city) == al.canon(a["city"] or ""))
            for h in _streets(street_of(a)) for x in want.get(h, ())
        ):  # fmt: skip
            ids.append(a["address_id"])
    if not ids:
        return []
    at = by_key(con, "names", "address_id", ids, "n")
    return _rows(con, f"""
        SELECT n.source_id || ':' || n.party_id AS ref, n.raw_name, n.party_kind, a.line1, a.city,
               a.state, a.zip5
        FROM names n JOIN addresses a USING (address_id)
        WHERE {at} {open_names("n")}
        ORDER BY n.raw_name, ref""")  # noqa: S608  # fmt: skip


CITED = "CITED PROPERTY"  # what an adapter calls a place its source prints with no name


def cited_papers(con: duckdb.DuckDBPyConnection, who: list[tuple[str, str]], hidden: Hidden,
                 untied: bool = False) -> dict[str, Any]:  # fmt: skip
    """Papers that print these places ((source_id, party_id)) and nobody's name (a sheriff's
    sale, a code violation, an unpaid utility charge), the newest first; `untied`: only those
    that print no parcel number either."""
    if not who:
        return {"rows": [], "total": 0}
    docs = _rows(con, f"""
        WITH said AS (SELECT DISTINCT source_id, instrument_uid FROM instrument_parties
                      WHERE list_contains(?, party_id)
                        AND list_contains(?, source_id || ':' || party_id))
        SELECT DISTINCT {PAPER} FROM instruments SEMI JOIN said USING (source_id, instrument_uid)
        WHERE {OPEN_DOC} ORDER BY recorded_on DESC NULLS LAST, instrument_uid""",  # noqa: S608
                 [[p for _s, p in who], [f"{s}:{p}" for s, p in who]])  # fmt: skip
    if untied and docs:
        uids = [str(d["instrument_uid"]) for d in docs]
        sql = f"""SELECT source_id, instrument_uid FROM instrument_parcels
                  WHERE {_of(con, "instrument_parcels", uids)}"""  # noqa: S608
        tied = set(con.execute(sql, [uids]).fetchall())
        docs = [d for d in docs if (d["source_id"], d["instrument_uid"]) not in tied]
    return {"rows": _drawn(con, docs[:MAX_PAPERS], hidden), "total": len(docs)}


def cited_at(con: duckdb.DuckDBPyConnection, address_ids: list[str],
             county: str) -> list[tuple[str, str]]:  # fmt: skip
    """The places a county's sources print with no name, at these addresses."""
    at = by_key(con, "names", "address_id", address_ids)
    sql = f"""SELECT source_id, party_id FROM names WHERE {at} AND raw_name = ?
              AND left(jurisdiction, 5) = ? {open_names()}"""  # noqa: S608
    return [(str(a), str(b)) for a, b in con.execute(sql, [CITED, county]).fetchall()]


def same_place(con: duckdb.DuckDBPyConnection, uid: str) -> tuple[list[str], int]:
    """The addresses that are this parcel's own, by the matcher's rule (resolve.LOTS_SQL): the
    same street line with a house number, and the same ZIP or the same town; and how many
    properties of its county stand there."""
    own = _rows(con, """SELECT DISTINCT street_key, zip5, upper(city) AS city
                        FROM parcels JOIN addresses ON address_id = situs_address_id
                        WHERE parcel_uid = ? AND regexp_matches(street_key, '^[0-9]+[A-Z]? .')""",
                [uid])  # fmt: skip
    if not own:
        return [], 0
    at = by_key(con, "addresses", "street_key", (o["street_key"] for o in own))
    ids = [str(a["address_id"]) for a in _rows(con, f"""
        SELECT address_id, street_key, zip5, upper(city) AS city FROM addresses
        WHERE {at}""")  # noqa: S608
        if any(a["street_key"] == o["street_key"]
               and any(a[k] and a[k] == o[k] for k in ("zip5", "city")) for o in own)]  # fmt: skip
    if not ids:
        return [], 0
    on = by_key(con, "parcels", "situs_address_id", ids)
    ((n,),) = con.execute(f"""SELECT count(DISTINCT parcel_uid) FROM parcels
        WHERE {on} AND left(parcel_uid, 5) = ?""", [uid[:5]]).fetchall()  # noqa: S608  # fmt: skip
    return ids, int(n)


def owned_by(con: duckdb.DuckDBPyConnection, refs: list[str]) -> list[str]:
    """The parcels these party records ("source_id:party_id") own."""
    if not refs:
        return []
    rows = con.execute("""
        SELECT DISTINCT parcel_uid FROM owners
        WHERE list_contains(?, party_id) AND list_contains(?, source_id || ':' || party_id)
        ORDER BY 1""", [[r.split(":", 1)[1] for r in refs], refs])  # fmt: skip
    return [str(r[0]) for r in rows.fetchall()]


PAPER = "source_id, instrument_uid, doc_type, doc_type_raw, recorded_on, amount, consideration"


FEW = 20  # papers looked up by their rows' positions: for more, reading the column is as quick


def _of(con: duckdb.DuckDBPyConnection, table: str, uids: list[str]) -> str:
    """The condition "a paper of this list", with the list itself as the query's parameter."""
    said = "list_contains(?, instrument_uid)"
    near = by_key(con, table, "instrument_uid", uids) if len(uids) <= FEW else ""
    return f"{near} AND {said}" if near else said


def _drawn(con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]],
           hidden: Hidden) -> list[dict[str, Any]]:  # fmt: skip
    """The papers with every party, the parcels they print and whether a recorded release cites
    them. A restricted source's paper, and a child-support or medical lien, is listed with its
    names withheld."""
    if not docs:
        return []
    uids = list({d["instrument_uid"] for d in docs})
    sides: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    on = f"""SELECT DISTINCT source_id, instrument_uid, party_id, role
             FROM instrument_parties WHERE {_of(con, "instrument_parties", uids)}"""  # noqa: S608
    for r in sorted(_with_names(con, _rows(con, on, [uids])), key=lambda r: str(r["role"])):
        line = (r["source_id"], r["instrument_uid"], r["role"], r["raw_name"])
        if line in seen:
            continue
        seen.add(line)
        if hidden(r["raw_name"]):
            r.update(raw_name=WITHHELD, name_key=None)
        sides[(r["source_id"], r["instrument_uid"])].append(r)
    printed: dict[tuple[str, str], list[str]] = defaultdict(list)
    lots_on = f"""SELECT DISTINCT source_id, instrument_uid, parcel_uid FROM instrument_parcels
                  WHERE {_of(con, "instrument_parcels", uids)} ORDER BY parcel_uid"""  # noqa: S608
    for a, b, lot in con.execute(lots_on, [uids]).fetchall():
        printed[(a, b)].append(str(lot))
    paid = search.released_docs(con, uids)
    closed = restricted_sources()
    private = set(
        con.execute(
            """SELECT source_id, instrument_uid FROM _private_docs
                                 WHERE list_contains(?, instrument_uid)""",
            [uids],
        ).fetchall()
    )
    for d in docs:
        k = (d["source_id"], d["instrument_uid"])
        shut = d["source_id"] in closed or k in private
        d.update(parties=[] if shut else sides[k], parcels=printed[k], released=is_paid(d, paid),
                 restricted=shut)  # fmt: skip
    return docs


def papers_of(
    con: duckdb.DuckDBPyConnection, places: Mapping[tuple[str, str], str | None], hidden: Hidden,
) -> tuple[list[dict[str, Any]], dict[str, int]]:  # fmt: skip
    """Papers naming these party records ((source_id, party_id) to its county), with this side's
    roles (_drawn): the newest MAX_PAPERS of each kind (group_of); and how many of each kind."""
    mine = _rows(con, f"""
        WITH mine AS (SELECT source_id, instrument_uid, min(party_id) AS party_id,
                             list(DISTINCT role ORDER BY role) AS roles
                      FROM instrument_parties
                      WHERE list_contains(?, party_id)
                        AND list_contains(?, source_id || ':' || party_id)
                        AND {OPEN_DOC} GROUP BY 1, 2)
        SELECT DISTINCT {PAPER}, party_id, roles
        FROM instruments JOIN mine USING (source_id, instrument_uid)
        ORDER BY recorded_on DESC NULLS LAST, instrument_uid""",  # noqa: S608
                 [[p for _s, p in places], [f"{s}:{p}" for s, p in places]])  # fmt: skip
    counts: Counter[str] = Counter()
    keep = []
    for r in mine:
        r["fips"] = places[(r["source_id"], r.pop("party_id"))]
        r["group"] = group_of(r["doc_type"], r["roles"], r["doc_type_raw"])
        counts[r["group"]] += 1
        if counts[r["group"]] <= MAX_PAPERS:
            keep.append(r)
    return _drawn(con, keep, hidden), dict(counts)


def is_paid(d: Mapping[str, Any], paid: set[tuple[str, str]]) -> bool:
    """A recorded release cites the paper, or the record itself says satisfied."""
    return (d["source_id"], d["instrument_uid"]) in paid or str(d["doc_type_raw"] or "").endswith(
        "(satisfied)"
    )


_LIEN_WORDS = re.compile(r"\b(LIENS?|JUDGE?MENTS?)\b", re.IGNORECASE)


def group_of(doc_type: str | None, roles: Iterable[str], printed: str | None = None) -> str:
    """Where a paper goes on a name's page: a debt this name owes, one it is owed, a loan it took
    or made, a payoff, a deed or something else. A role the county does not print stays
    "unsided", and a paper filed as other whose printed name says lien or judgment is set apart."""
    side = set(roles)
    if doc_type in DEBT_TYPES:
        if side & set(OWES):
            return "owes"
        return "is_owed" if side & set(HOLDS) else "unsided"
    if doc_type in LOANS:
        return "lent" if side & set(HOLDS) and not side & set(OWES) else "loan"
    if doc_type in ("RELEASE", "PARTIAL_RELEASE", "SATISFACTION"):
        return "payoff"
    if doc_type in (None, "OTHER") and _LIEN_WORDS.search(printed or ""):
        return "says_lien"
    return "deed" if doc_type == "DEED" else "other"


def person(con: duckdb.DuckDBPyConnection, key: str,
           county: str | None = None) -> dict[str, Any] | None:  # fmt: skip
    """Everything under exactly these name words (name_key): properties, papers by kind,
    addresses, and linked names. Records of one name can be different people: nothing here is
    merged."""
    ready(con)
    here = "AND left(jurisdiction, 5) = ?" if county else ""
    recs = _rows(con, f"""
        SELECT source_id, party_id, raw_name, party_kind, left(jurisdiction, 5) AS fips,
               address_id, name_flag, coalesce(name_suffix(raw_name), '') AS ending
        FROM names WHERE name_key = ? {here} {open_names()}
        ORDER BY source_id, party_id""", [key, *([county] if county else [])])  # noqa: S608  # fmt: skip
    hidden = Hidden()
    if not key or not recs:
        return None
    if any(hidden(r["raw_name"]) for r in recs):
        return {"withheld": True}
    uids = owned_by(con, [f"{r['source_id']}:{r['party_id']}" for r in recs])
    where = {(str(r["source_id"]), str(r["party_id"])): r["fips"] for r in recs}
    papers, counts = papers_of(con, where, hidden)
    court, court_counts = judged(con, where, hidden)
    places = search.addresses_by_id(con, {r["address_id"] for r in recs})
    # a line with no number (a town, general delivery) is no address two people share
    shared = {i for i, a in places.items() if re.search(r"\d", street_of(a))}
    names = Counter(str(r["raw_name"]) for r in recs)
    return {
        "key": key, "name": min(names, key=lambda n: (-names[n], n)), "printed": sorted(names),
        "records": len(recs), "endings": endings(r["ending"] for r in recs),
        "counties": sorted({r["fips"] for r in recs if r["fips"]}),
        "flag": next((r["name_flag"] for r in recs if r["name_flag"]), None),
        "properties": lots(con, uids, hidden), "papers": papers, "counts": counts,
        "court": court, "court_counts": court_counts,
        "addresses": sorted({mail_of(a, hidden) for a in places.values()} - {""}),
        "linked": linked(con, key, [*papers, *court], uids, shared, hidden),
    }  # fmt: skip


def linked(
    con: duckdb.DuckDBPyConnection, key: str, papers: list[dict[str, Any]], uids: list[str],
    places: set[str], hidden: Hidden,
) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Names tied to this one: owning a property with it, on the same paper or court case (lenders,
    creditors and trustees left out: they are on everybody's), and at the same mailing address.
    `total` counts them all, `rows` the first MAX_LINKED. Co-owners are read from the first
    MAX_TIED properties."""
    found: dict[str, list[dict[str, Any]]] = {"owner": [], "paper": [], "address": []}
    with_it: dict[str, dict[str, Any]] = {}
    for o in owners_of(con, uids[:MAX_TIED]) if uids else []:
        if o["name_key"] not in (None, "", key) and not o["name_flag"]:
            r = with_it.setdefault(o["name_key"], {**o, "lots": set()})  # owners_of is by name
            r["lots"].add(o["parcel_uid"])
    found["owner"] = [{**r, "n": len(r["lots"])} for r in with_it.values()]
    on: dict[str, dict[str, Any]] = {}
    for d in papers:
        for k, raw in {(p["name_key"], p["raw_name"]) for p in d["parties"]
                       if p["name_key"] not in (None, "", key)
                       and p["role"] not in search.HUB_ROLES}:  # fmt: skip
            r = on.setdefault(k, {"name_key": k, "raw_name": raw, "papers": set()})
            r["raw_name"] = min(r["raw_name"], raw)
            r["papers"].add((d["source_id"], d.get("instrument_uid") or d["case_uid"]))
    found["paper"] = [{**r, "n": len(r["papers"])} for r in on.values()]
    if places:
        found["address"] = _rows(con, f"""
            SELECT name_key, min(raw_name) AS raw_name, count(DISTINCT source_id) AS n
            FROM names WHERE list_contains(?, address_id) AND name_key <> ?
              AND name_flag IS NULL {open_names()}
            GROUP BY 1""", [sorted(places), key])  # noqa: S608  # fmt: skip
    out = {}
    for k, v in found.items():
        rows = sorted((r for r in v if not hidden(r["raw_name"])),
                      key=lambda r: (-r["n"], r["raw_name"], r["name_key"]))  # fmt: skip
        out[k] = {"rows": rows[:MAX_LINKED], "total": len(rows)}
    return out


def parcel(con: duckdb.DuckDBPyConnection, uid: str) -> dict[str, Any] | None:
    """One parcel by its full number: the roll's record, the papers and lists that print its
    number, and the debts and loans recorded under an owner's name elsewhere, each graded. A
    number only a paper, a tax list or a list of values prints is answered too (`on_roll` false)."""
    ready(con)
    hidden = Hidden()
    docs = _rows(con, f"""
        SELECT DISTINCT {PAPER} FROM instruments
        WHERE (source_id, instrument_uid) IN (
            SELECT (source_id, instrument_uid) FROM instrument_parcels WHERE parcel_uid = ?)
        ORDER BY recorded_on DESC NULLS LAST, instrument_uid""", [uid])  # noqa: S608  # fmt: skip
    on_it = {(d["source_id"], d["instrument_uid"]) for d in docs}
    papers = _drawn(con, docs[:MAX_ON_LOT], hidden)
    lists = _rows(con, """SELECT DISTINCT source_id, certificate_no, status_raw, times_listed,
                                 observed_on
                          FROM tax_delinquencies WHERE parcel_uid = ?
                          ORDER BY observed_on DESC, certificate_no""", [uid])  # fmt: skip
    (top,) = brief(con, [uid], hidden)
    if not (top["on_roll"] or top["value_source"] or papers or lists):
        return None
    use = _rows(con, "SELECT source_id, land_use_desc FROM parcels WHERE parcel_uid = ? "
                     "ORDER BY land_use_desc NULLS LAST", [uid])  # fmt: skip
    acres = _rows(con, "SELECT max(acres) AS acres FROM parcel_acres WHERE parcel_uid = ?", [uid])
    owners = owners_of(con, [uid])
    mail = search.addresses_by_id(con, (o["address_id"] for o in owners))
    for o in owners:
        o["ref"] = f"{o['source_id']}:{o['party_id']}"
        o["mail"] = mail_of(mail.get(o["address_id"] or ""), hidden)
    seen = [o for o in owners if not hidden(o["raw_name"])]
    spots, sharing = same_place(con, uid)
    return {
        **top, "uid": uid, "land_use": use[0]["land_use_desc"] if use else None,
        "acres": acres[0]["acres"], "sources": sorted({r["source_id"] for r in use}),
        "owners": seen, "kept_back": len(owners) - len(seen),
        "papers": papers, "on_it": len(docs), "tax_lists": lists,
        "cited": {**cited_papers(con, cited_at(con, spots, uid[:5]), hidden, untied=True),
                  "sharing": sharing},
        "same_name": same_name_debts(con, seen, on_it),
    }  # fmt: skip


def same_name_debts(
    con: duckdb.DuckDBPyConnection, owners: list[dict[str, Any]], skip: set[tuple[str, str]]
) -> dict[str, Any]:
    """Debts, loans and court judgments under an owner's exact name words and not already on the
    parcel, each with its identity grade: the best of any party of those words against any owner
    of them, for a father and a son can own, or owe, together. The best grades first, then the
    newest. `sided` is false where the paper does not print whether the name owes. `skipped`:
    owners whose flagged or one-word name is not looked up; `ungraded`: older papers past
    MAX_GRADED."""
    use: dict[str, list[dict[str, Any]]] = defaultdict(list)
    skipped = {}
    for o in owners:
        if o["name_key"] and " " in o["name_key"] and not o["name_flag"]:
            use[o["name_key"]].append(o)
        else:
            skipped[o["raw_name"]] = {"raw_name": o["raw_name"], "name_key": o["name_key"]}
    out = {"rows": [], "total": 0, "payoffs": 0, "ungraded": 0, "skipped": [*skipped.values()]}
    if not use:
        return out
    hits = _rows(con, f"""
        SELECT n.name_key, n.source_id, n.party_id, ip.instrument_uid, i.doc_type,
               i.doc_type_raw, i.recorded_on, i.amount, left(n.jurisdiction, 5) AS fips,
               list(DISTINCT ip.role) AS roles
        FROM names n JOIN instrument_parties ip USING (source_id, party_id)
        JOIN instruments i USING (source_id, instrument_uid)
        WHERE list_contains(?, n.name_key) {open_names("n")}
          AND i.doc_type IN {(*DEBT_TYPES, "MORTGAGE", "DEED_OF_TRUST", *PAYOFFS)} AND {OPEN_DOC}
        GROUP BY ALL
        ORDER BY i.recorded_on DESC NULLS LAST, ip.instrument_uid, n.party_id""",  # noqa: S608
                 [list(use)])  # fmt: skip
    debts: dict[tuple[str, str], dict[str, Any]] = {}
    payoffs = set()
    for h in hits:
        k, side = (h["source_id"], h["instrument_uid"]), set(h["roles"])
        owes = bool(side & {*OWES, *(() if h["doc_type"] in DEBT_TYPES else ("grantor",))})
        if not owes and side & set(HOLDS):
            continue
        if h["doc_type"] in PAYOFFS:
            payoffs.add(k)
        elif k not in skip:
            d = debts.setdefault(k, {**h, "sided": False, "who": set()})
            d["sided"] |= owes
            d["who"].add((f"{h['source_id']}:{h['party_id']}", h["name_key"]))
    for h in _judged_names(con, list(use)):
        ref = (f"{h['source_id']}:{h['party_id']}", h["name_key"])
        k = (h["source_id"], h["instrument_uid"])
        debts.setdefault(k, {**h, "sided": True, "who": set()})["who"].add(ref)
    found = sorted(debts.values(), key=lambda d: str(d["recorded_on"] or ""), reverse=True)
    rows = found[:MAX_GRADED]
    refs = {ref for h in rows for ref, _k in h["who"]}
    names = search.pair_names(con, refs | {o["ref"] for v in use.values() for o in v})
    paid = search.released_docs(con, {h["instrument_uid"] for h in rows})
    order = (*"ABC", "reject")
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for h in rows:
        graded = []
        for ref, k in sorted(h["who"]):
            for o in use[k]:
                if (ref, o["ref"]) not in seen:
                    seen[(ref, o["ref"])] = search.grade_pair(con, ref, o["ref"], names)
                graded.append((seen[(ref, o["ref"])], o))
        g, o = min(graded, key=lambda x: order.index(x[0]["grade"]))
        h.update(grade=g["grade"], why=g["rule"], owner=o["raw_name"], name_key=o["name_key"],
                 released=h.get("ended") == "satisfied" or is_paid(h, paid))  # fmt: skip
    rows.sort(key=lambda h: order.index(h["grade"]))
    return {**out, "rows": rows[:MAX_SHOWN], "total": len(debts), "payoffs": len(payoffs),
            "ungraded": len(debts) - len(rows)}  # fmt: skip


def _judged_names(con: duckdb.DuckDBPyConnection, keys: list[str]) -> list[dict[str, Any]]:
    """Court judgments a name of exactly these words owes (_COURT "against"), one row per party
    record of the name that is on the owing side, shaped like a paper: its uid is the
    judgment's. `amounts`: every amount printed for it."""
    return _rows(con, f"""
        WITH who AS (SELECT source_id, party_id, name_key, left(jurisdiction, 5) AS fips
                     FROM names WHERE list_contains(?, name_key) {open_names()}),
        {_COURT},
        mine AS (SELECT * FROM sided WHERE side = 'against'),
        owing AS (
            SELECT DISTINCT m.name_key, m.source_id, m.judgment_uid, w.party_id, w.fips
            FROM mine m JOIN judgment_obligors o USING (source_id, judgment_uid)
            JOIN who w ON w.source_id = o.source_id AND w.party_id = o.party_id
                      AND w.name_key = m.name_key
            UNION SELECT m.name_key, m.source_id, m.judgment_uid, w.party_id, w.fips
            FROM mine m ANTI JOIN listed USING (source_id, judgment_uid)
            JOIN case_parties c ON c.source_id = m.source_id AND c.case_uid = m.case_uid
                               AND c.role IN ('debtor', 'borrower')
            JOIN who w ON w.source_id = c.source_id AND w.party_id = c.party_id
                      AND w.name_key = m.name_key)
        SELECT o.name_key, o.source_id, o.party_id, o.judgment_uid AS instrument_uid,
               'COURT_JUDGMENT' AS doc_type, 'Court judgment' AS doc_type_raw,
               max(j.entered_on) AS recorded_on, max(j.principal) AS amount, o.fips,
               list(DISTINCT j.principal ORDER BY j.principal) AS amounts,
               any_value(m.ended) AS ended
        FROM owing o JOIN mine m USING (name_key, source_id, judgment_uid)
        JOIN judgment_ids j USING (source_id, judgment_uid) GROUP BY ALL
        ORDER BY recorded_on DESC NULLS LAST, instrument_uid, o.party_id""",  # noqa: S608
                 [keys])  # fmt: skip


PAYOFFS = ("RELEASE", "PARTIAL_RELEASE", "SATISFACTION")


# -- what is covered, and how old it is --------------------------------------------------------


def read_dates(con: duckdb.DuckDBPyConnection, source: Any) -> dict[str, dict[str, str]]:
    """{source_id: {first, last}}: the days each indexed source was read from its publisher
    (fetch_log.retrieved_at in the lake). The index does not hold them."""
    out = {}
    for (sid,) in con.execute("SELECT source_id FROM sources ORDER BY 1").fetchall():
        files = source.files(sid, "fetch_log")
        row = con.execute("SELECT min(retrieved_at)::DATE, max(retrieved_at)::DATE "
                          "FROM read_parquet(?, union_by_name = true)", [files]
                          ).fetchone() if files else None  # fmt: skip
        if row and row[0]:
            out[str(sid)] = {"first": str(row[0]), "last": str(row[1])}
    return out


def coverage(con: duckdb.DuckDBPyConnection, read: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Per county of the states in the index: properties; recorded papers (how many print a parcel
    number, how many print neither that nor a name, first and last date), the parcel numbers they
    print and how many of those the roll does not list (written another way, or gone); sales an
    assessor or the state lists, tax and code lists, and court judgments; what the index holds none
    of; and each source's age. A county with nothing is listed as not held. `nowhere`: the papers
    and sales whose source gives no county; `private`: how many papers and cases find nobody."""
    held = con.execute("SELECT DISTINCT state FROM sources WHERE state IS NOT NULL ORDER BY 1")
    states = [str(r[0]) for r in held.fetchall()]
    ready(con)
    zero = (
        "properties",
        "addressed",
        "papers",
        "on_parcel",
        "numbers",
        "off_roll",
        "lost",
        "by_name",
        "lists",
        "sales",
        "judgments",
    )
    table: dict[str, dict[str, Any]] = {
        c.fips5: dict.fromkeys(zero, 0) | {"fips": c.fips5, "county": c.name, "state": c.state,
                                           "first": None, "last": None, "judged_first": None,
                                           "judged_last": None, "sources": set()}
        for c in counties() if c.state in states}  # fmt: skip
    nowhere: dict[str, Any] = dict.fromkeys(zero, 0) | {"first": None, "last": None,
                                                        "sources": set()}  # fmt: skip
    for f, n, at, sids in con.execute("""
        SELECT left(parcel_uid, 5), count(DISTINCT md5_number_lower(parcel_uid)),
               count(DISTINCT md5_number_lower(parcel_uid)) FILTER (situs_address_id IS NOT NULL),
               list(DISTINCT source_id)
        FROM parcels GROUP BY 1""").fetchall():  # fmt: skip
        if f in table:
            table[f]["properties"], table[f]["addressed"] = int(n), int(at)
            table[f]["sources"] |= set(sids)
    for f, sids in con.execute("""SELECT left(parcel_uid, 5), list(DISTINCT source_id)
                                  FROM parcel_values GROUP BY 1""").fetchall():  # fmt: skip
        if f in table:
            table[f]["sources"] |= set(sids)
    for f, sid, n in con.execute("""SELECT left(parcel_uid, 5), source_id, count(*)
                                    FROM tax_delinquencies GROUP BY ALL""").fetchall():  # fmt: skip
        if f in table:
            table[f]["lists"] += int(n)
            table[f]["sources"].add(sid)
    # A paper's county is its parties'; one that prints no name, or only the state, has its
    # parcel's, or that of its source when the source is of one county; else it is `nowhere`.
    # Sources are told apart by a number and papers by half of an MD5 (DuckDB's own hash() is not
    # unique enough): the full texts of a large state's papers do not fit in memory. A date after
    # today is a slip in the source, not how far it goes.
    paper = "md5_number_lower(s || ' ' || instrument_uid)"
    for f, sid, n, tied, lost, alone, sold, lo, hi, book in con.execute(f"""
        WITH src AS (SELECT source_id, row_number() OVER (ORDER BY source_id) AS s,
                            source_id IN (SELECT source_id FROM _books) AS book FROM sources),
             place AS (SELECT s, {paper} AS h,
                              min(left(jurisdiction, 5)) FILTER (length(jurisdiction) >= 5) AS fips
                       FROM instrument_parties JOIN names USING (source_id, party_id)
                       JOIN src USING (source_id) GROUP BY 1, 2),
             home AS (SELECT s, min(fips) AS fips FROM place GROUP BY 1
                      HAVING count(DISTINCT fips) = 1 AND count(*) = count(fips)),
             tied AS (SELECT s, {paper} AS h, min(left(parcel_uid, 5)) AS fips,
                             true AS tie
                      FROM instrument_parcels JOIN src USING (source_id) GROUP BY 1, 2),
             paper AS (SELECT s, {paper} AS h, max(recorded_on) AS recorded_on,
                              bool_or(doc_type IN ('DEED', 'LAND_CONTRACT')) AS sale,
                              bool_or(NOT ({OPEN_DOC})) AS shut  -- its names are left out
                       FROM instruments JOIN src USING (source_id)
                       WHERE (book OR doc_type NOT IN {PAYOFFS}) {not_restricted("source_id")}
                       GROUP BY 1, 2),
             told AS (SELECT coalesce(p.fips, t.fips, h.fips) AS fips, i.s, count(*) AS n,
                             count(tie) AS tied,
                             count(*) FILTER (p.h IS NULL AND tie IS NULL AND NOT shut) AS lost,
                             count(*) FILTER (p.h IS NOT NULL AND tie IS NULL) AS alone,
                             count(*) FILTER (sale) AS sold, min(recorded_on) AS lo,
                             max(recorded_on) FILTER (recorded_on <= current_date) AS hi
                      FROM paper i LEFT JOIN place p USING (s, h) LEFT JOIN home h USING (s)
                      LEFT JOIN tied t USING (s, h) GROUP BY 1, 2)
        SELECT fips, source_id, n, tied, lost, alone, sold, lo, hi, book
        FROM told JOIN src USING (s)""").fetchall():  # noqa: S608  # fmt: skip
        c = table.get(f, nowhere)
        c["sources"].add(sid)
        c["lost"] += int(lost)
        if book:
            c["papers"] += int(n)
            c["on_parcel"] += int(tied)
            c["by_name"] += int(alone)
            c["first"] = min(filter(None, (c["first"], lo)), default=None)
            c["last"] = max(filter(None, (c["last"], hi)), default=None)
        else:
            c["sales"] += int(sold)
            c["lists"] += int(n) - int(sold)
    for f, n, off in con.execute("""
        WITH printed AS (SELECT DISTINCT left(parcel_uid, 5) AS fips,
                                md5_number_lower(parcel_uid) AS h
                         FROM instrument_parcels SEMI JOIN _books USING (source_id)),
             roll AS (SELECT DISTINCT md5_number_lower(parcel_uid) AS h FROM parcels
                      WHERE left(parcel_uid, 5) IN (SELECT fips FROM printed))
        SELECT fips, count(*), count(*) FILTER (roll.h IS NULL)
        FROM printed LEFT JOIN roll USING (h) GROUP BY 1""").fetchall():  # fmt: skip
        if f in table:
            table[f]["numbers"], table[f]["off_roll"] = int(n), int(off)
    unplaced = 0  # judgments whose court gives a state and no county
    for f, n, lo, hi, sids in con.execute(f"""
        WITH place AS (SELECT source_id, case_uid, min(left(jurisdiction, 5)) AS fips
                       FROM case_parties JOIN names USING (source_id, party_id) GROUP BY 1, 2)
        SELECT fips, count(DISTINCT md5_number_lower(j.source_id || ' ' || j.judgment_uid)),
               min(j.entered_on),
               max(j.entered_on) FILTER (j.entered_on <= current_date), list(DISTINCT j.source_id)
        FROM judgment_ids j LEFT JOIN place USING (source_id, case_uid)
        WHERE true {not_restricted("j.source_id")} GROUP BY 1""").fetchall():  # noqa: S608  # fmt: skip
        if f in table:
            table[f].update(judgments=int(n), judged_first=lo, judged_last=hi)
            table[f]["sources"] |= set(sids)
        else:
            unplaced += int(n)
    empty = [label for label, t in (("court cases", "cases"), ("business registrations",
             "businesses"), ("bankruptcies", "bankruptcies"))
             if not con.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone()]  # noqa: S608  # fmt: skip
    for c in table.values():
        ages = [read[s] for s in c["sources"] if s in read]
        c["oldest_read"] = min((a["first"] for a in ages), default=None)
        c["newest_read"] = max((a["last"] for a in ages), default=None)
        c["sources"] = sorted(c["sources"])
    private = con.execute("""SELECT (SELECT count(*) FROM _private_docs)
                                    + (SELECT count(*) FROM _private_cases)""").fetchone()
    made = con.execute("SELECT max(indexed_at)::DATE FROM sources").fetchone()
    return {"states": states, "counties": sorted(table.values(), key=lambda c: c["fips"]),
            "missing": empty, "unplaced": unplaced, "nowhere": nowhere,
            "private": int(private[0]) if private else 0, "made": made[0] if made else None,
            "suppression": search.suppression_keys() is not None}  # fmt: skip
