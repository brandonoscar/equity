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
from datetime import date
from typing import Any

import duckdb

from equity import address_lines as al
from equity import search
from equity.forensic import HOLDS, OWES
from equity.geo import counties
from equity.search_index import DEBT_TYPES, not_restricted

LOANS = ("MORTGAGE", "DEED_OF_TRUST", "LAND_CONTRACT", "ASSIGNMENT", "MODIFICATION")
MAX_NAMES = 40  # names on a results page
MAX_PAPERS = 200  # papers on a name's page, newest first
MAX_GRADED = 40  # same-name debts graded on a parcel's page, newest first
MAX_LINKED = 30  # linked names of each kind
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
    return str(on.year) if (on.month, on.day) == (1, 1) else on.isoformat()


def kind_of(q: str) -> str:
    """What a question looks like: a parcel number (one run of five digits or more, or digits with
    dashes and spaces), an address (a house number and words, or a PO box), else a name."""
    said = q.strip().upper()
    if sum(c.isdigit() for c in said) >= 5 and (
        " " not in said or not re.search(r"[A-Z]{2}", said)
    ):
        return "parcel"
    house = r"\d+[A-Z]?(?:[-/ ]\d+/?\d*)? +.*[A-Z]{2}"
    return "address" if re.match(rf"{house}|P\.? ?O\.? *BOX\b", said) else "name"


def parcels_like(con: duckdb.DuckDBPyConnection, q: str, limit: int = 25) -> list[dict[str, Any]]:
    """Parcels whose number is the one typed: as the index or the county prints it, with or
    without dashes and spaces. A typed number is never completed or guessed at."""
    bare = re.sub(r"[^0-9A-Z]", "", q.upper())
    if not bare:
        return []
    uids = _rows(con, """
        SELECT DISTINCT parcel_uid FROM parcels
        WHERE parcel_uid = ? OR parid_raw = ?
           OR regexp_replace(upper(parid_raw), '[^0-9A-Z]', '', 'g') = ?
           OR regexp_replace(upper(parcel_uid), '[^0-9A-Z]', '', 'g') = ?
        ORDER BY parcel_uid LIMIT ?""", [q.strip(), q.strip(), bare, bare, limit])  # fmt: skip
    return brief(con, [str(r["parcel_uid"]) for r in uids])


def brief(con: duckdb.DuckDBPyConnection, uids: list[str]) -> list[dict[str, Any]]:
    """One line per parcel: address, county, value with its year, owners' printed names."""
    if not uids:
        return []
    rows = _rows(con, """
        SELECT p.parcel_uid, any_value(a.line1) AS line1, any_value(a.city) AS city,
               any_value(a.zip5) AS zip5, max(v.tax_year) AS tax_year,
               arg_max(v.appraised_total, v.tax_year) AS appraised_total,
               arg_max(v.assessed_value, v.tax_year) AS assessed_value
        FROM parcels p LEFT JOIN addresses a ON a.address_id = p.situs_address_id
        LEFT JOIN parcel_values v ON v.source_id = p.source_id AND v.parcel_uid = p.parcel_uid
        WHERE list_contains(?, p.parcel_uid) GROUP BY 1""", [uids])  # fmt: skip
    owned = _rows(con, """
        SELECT o.parcel_uid, list(DISTINCT n.raw_name ORDER BY n.raw_name) AS owners
        FROM owners o JOIN names n USING (source_id, party_id)
        WHERE list_contains(?, o.parcel_uid) GROUP BY 1""", [uids])  # fmt: skip
    owners = {r["parcel_uid"]: r["owners"] for r in owned}
    known = {r["parcel_uid"]: r for r in rows}
    return [{**known.get(u, {"parcel_uid": u}), "owners": owners.get(u, [])} for u in uids]


def people(
    con: duckdb.DuckDBPyConnection, name: str, county: str | None = None, limit: int = MAX_NAMES
) -> dict[str, Any]:
    """The names that answer `name`, best first, each with what is recorded under exactly that
    name: properties, debts, loans and papers, by county. One line is one name, which can be
    several people. `more`: how many names fit besides those listed."""
    key = search.query_key(con, name)
    found = search.matches(con, name, key) if key else {}
    if not found:
        return {"names": [], "more": 0}
    where, params = "list_contains(?, name_key)", [list(found)]
    if county:
        where += " AND left(jurisdiction, 5) = ?"
        params.append(county)  # type: ignore[arg-type]
    rows = _rows(con, f"""
        SELECT name_key, any_value(party_kind) AS kind, count(*) AS records,
               mode(raw_name) AS raw_name, bool_and(name_flag IS NOT NULL) AS flagged,
               list(DISTINCT raw_name ORDER BY raw_name)[1:50] AS printed
        FROM names WHERE {where} {not_restricted("source_id")} GROUP BY 1""", params)  # noqa: S608  # fmt: skip
    hidden = search.suppression_keys()
    out: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    kept_back = 0
    for r in rows:
        ms = [m for raw in r["printed"]
              if (m := search.best(found[r["name_key"]], raw, r["kind"]))]  # fmt: skip
        if not ms:
            continue
        if search.suppressed(r["raw_name"], hidden):
            kept_back += 1
            continue
        m = max(ms, key=lambda x: (x.score, x.sim))
        order = (-m.score, r["flagged"], -m.sim, r["raw_name"])
        out.append((order, {**r, "rule": m.rule, "score": m.score}))
    out.sort(key=lambda x: x[0])
    names = [r for _o, r in out[:limit]]
    counts = tally(con, [r["name_key"] for r in names], county)
    for r in names:
        r.update(counts[r["name_key"]])
    return {"names": names, "more": len(out) - len(names), "kept_back": kept_back}


def tally(
    con: duckdb.DuckDBPyConnection, keys: list[str], county: str | None = None
) -> dict[str, dict[str, Any]]:
    """Under each name_key: distinct properties owned, debts and loans it is on the owing side
    of, all papers, and the counties. A payoff may stand behind any debt or loan."""
    out: dict[str, dict[str, Any]] = {
        k: {"properties": 0, "debts": 0, "loans": 0, "papers": 0, "counties": []} for k in keys
    }
    if not keys:
        return out
    here = "AND left(jurisdiction, 5) = ?" if county else ""
    params: list[Any] = [keys, *([county] if county else [])]
    who = f"""WITH who AS (SELECT source_id, party_id, name_key, left(jurisdiction, 5) AS fips
              FROM names WHERE list_contains(?, name_key) {here}
              {not_restricted("source_id")})"""  # noqa: S608
    for k, n in con.execute(f"""{who}
        SELECT w.name_key, count(DISTINCT o.parcel_uid)
        FROM owners o JOIN who w USING (source_id, party_id) GROUP BY 1""",  # noqa: S608
                            params).fetchall():  # fmt: skip
        out[str(k)]["properties"] = int(n)
    for k, debts, loans, papers in con.execute(f"""{who}, papers AS (
            SELECT DISTINCT w.name_key, ip.source_id, ip.instrument_uid, ip.role
            FROM instrument_parties ip JOIN who w USING (source_id, party_id))
        SELECT p.name_key,
               count(DISTINCT p.instrument_uid) FILTER (i.doc_type IN {DEBT_TYPES}
                   AND p.role IN {tuple(OWES)}),
               count(DISTINCT p.instrument_uid) FILTER (
                   i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
                   AND p.role IN {(*OWES, "grantor")}),
               count(DISTINCT p.instrument_uid)
        FROM papers p JOIN instruments i USING (source_id, instrument_uid) GROUP BY 1""",  # noqa: S608
                                              params).fetchall():  # fmt: skip
        out[str(k)].update(debts=int(debts), loans=int(loans), papers=int(papers))
    seen = f"{who} SELECT name_key, list(DISTINCT fips ORDER BY fips) FROM who GROUP BY 1"  # noqa: S608
    for k, fips in con.execute(seen, params).fetchall():
        out[str(k)]["counties"] = [f for f in fips if f]
    return out


def find(con: duckdb.DuckDBPyConnection, q: str, how: str = "auto",
         county: str | None = None) -> dict[str, Any]:  # fmt: skip
    """The answer to one question. `how`: name, address or parcel; auto reads it off the question
    and, when that finds nothing, tries the question as a name (84 LUMBER starts like a house
    number)."""
    q = q.strip()[:MAX_QUERY]
    kind = how if how in ("name", "address", "parcel") else kind_of(q)
    out: dict[str, Any] = {"q": q, "kind": kind, "parcels": [], "mailed": [], "parties": [],
                           "names": [], "more": 0, "notes": []}  # fmt: skip
    if not q:
        return out
    if kind == "parcel":
        out["parcels"] = parcels_like(con, q)
    elif kind == "address":
        got = search.address_search(con, q)
        seen = {p["ref"] for p in got["parties"]}
        got["parties"] += [p for p in unsplit_at(con, q) if p["ref"] not in seen]
        out["parcels"] = brief(con, list(dict.fromkeys(p["parcel_uid"] for p in got["parcels"])))
        out["parties"] = got["parties"]
        out["notes"] = [str(v) for n in got.get("notes", []) for v in n.values()]
        here = {p["parcel_uid"] for p in out["parcels"]}
        out["mailed"] = brief(con, [u for u in owned_by(con, [p["ref"] for p in got["parties"]])
                                    if u not in here][:MAX_PAPERS])  # fmt: skip
        if county:
            for k in ("parcels", "mailed"):
                out[k] = [p for p in out[k] if p["parcel_uid"][:5] == county]
    if how == "auto" and kind == "address" and not out["parcels"] and not out["parties"]:
        out["parcels"] = parcels_like(con, q)
    if kind == "name" or (how == "auto" and not out["parcels"] and not out["parties"]):
        got = people(con, q, county)
        if kind != "name" and got["names"]:
            out["notes"].append(f"No {kind} matches. These are names like it.")
            out["kind"] = "name"
        out.update(got)
    return out


def street_of(r: Mapping[str, Any]) -> str:
    """The street line without the city, state and ZIP some rolls print again at its end
    ("8 MAIN ST TESTVILLE WV 26199"), when they are the record's own."""
    line = str(r.get("line1") or "")
    if not (r.get("city") and r.get("zip5")):
        return line
    town = r"[\s,]+".join(re.escape(w) for w in str(r["city"]).split())
    end = (
        rf"[\s,]+{town}[\s,]+{r.get('state') or '[A-Z]{2}'}[\s,]+{r['zip5']}(?:[\s-]*\d{{4}})?\s*$"
    )
    return re.sub(end, "", line, flags=re.IGNORECASE)


def mail_of(a: Mapping[str, Any] | None) -> str:
    """An address row on one line."""
    return search._addr_text({**a, "line1": street_of(a)}) if a else ""


def unsplit_at(con: duckdb.DuckDBPyConnection, q: str, limit: int = 50) -> list[dict[str, Any]]:
    """Names at this address where the record repeats its city, state and ZIP on the street line
    (street_of). address_search looks a street up by its whole line, so it does not find them.
    The street must be the one asked for, and any city, state or ZIP asked for the record's."""
    asks = [al.Reading(q), *al.read(q)]
    want: dict[str, list[al.Reading]] = defaultdict(list)
    for x in asks:
        want[al.canon(x.street)].append(x)
    keys = [k for x in asks for k in al.keys(x.street) if " " in k]
    starts = sorted({(k.split(" ")[0] if k[0].isdigit() else k) + " " for k in keys})
    if not starts:
        return []
    ids = []
    near = " OR ".join("starts_with(street_key, ?)" for _ in starts)
    for a in _rows(con, f"""SELECT address_id, line1, city, state, zip5 FROM addresses
                            WHERE zip5 IS NOT NULL AND city IS NOT NULL AND ({near})""", starts):  # noqa: S608  # fmt: skip
        line = street_of(a)
        if line != a["line1"] and any(
            (not x.zip5 or x.zip5 == a["zip5"]) and (not x.state or x.state == a["state"])
            and (not x.city or bool(x.zip5 and x.sure) or al.canon(x.city) == al.canon(a["city"]))
            for x in want.get(al.canon(line), ())
        ):  # fmt: skip
            ids.append(a["address_id"])
    return _rows(con, f"""
        SELECT n.source_id || ':' || n.party_id AS ref, n.raw_name, n.party_kind, a.line1, a.city,
               a.state, a.zip5
        FROM names n JOIN addresses a USING (address_id)
        WHERE list_contains(?, n.address_id) {not_restricted("n.source_id")}
        ORDER BY n.raw_name, ref LIMIT ?""", [ids, limit]) if ids else []  # noqa: S608  # fmt: skip


def owned_by(con: duckdb.DuckDBPyConnection, refs: list[str]) -> list[str]:
    """The parcels these party records ("source_id:party_id") own."""
    rows = con.execute("""
        SELECT DISTINCT parcel_uid FROM owners
        WHERE list_contains(?, source_id || ':' || party_id) ORDER BY 1""",
                       [refs]) if refs else None  # fmt: skip
    return [str(r[0]) for r in rows.fetchall()] if rows else []


def papers_of(con: duckdb.DuckDBPyConnection, refs: Iterable[tuple[str, str]],
              limit: int = MAX_PAPERS) -> tuple[list[dict[str, Any]], int]:  # fmt: skip
    """Papers naming these party records, newest first, with this side's role, every party, the
    parcels the paper prints and whether a recorded release cites it; and how many there are."""
    who = [f"{s}:{p}" for s, p in refs]
    if not who:
        return [], 0
    mine = _rows(con, """
        SELECT i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on,
               i.amount, i.consideration, left(any_value(n.jurisdiction), 5) AS fips,
               list(DISTINCT ip.role ORDER BY ip.role) AS roles,
               count(*) OVER () AS total
        FROM names n JOIN instrument_parties ip USING (source_id, party_id)
        JOIN instruments i USING (source_id, instrument_uid)
        WHERE list_contains(?, n.source_id || ':' || n.party_id)
        GROUP BY ALL
        ORDER BY i.recorded_on DESC NULLS LAST, i.instrument_uid LIMIT ?""",
                 [who, limit])  # fmt: skip
    total = int(mine[0]["total"]) if mine else 0
    uids = [r["instrument_uid"] for r in mine]
    sides: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in _rows(con, f"""
        SELECT ip.source_id, ip.instrument_uid, ip.role, n.raw_name, n.name_key
        FROM instrument_parties ip JOIN names n USING (source_id, party_id)
        WHERE list_contains(?, ip.instrument_uid) {not_restricted("ip.source_id")}
        ORDER BY ip.role, n.raw_name""", [uids]):  # noqa: S608  # fmt: skip
        sides[(r["source_id"], r["instrument_uid"])].append(r)
    lots: dict[tuple[str, str], list[str]] = defaultdict(list)
    for r in _rows(con, """SELECT DISTINCT source_id, instrument_uid, parcel_uid
                           FROM instrument_parcels WHERE list_contains(?, instrument_uid)
                           ORDER BY parcel_uid""", [uids]):  # fmt: skip
        lots[(r["source_id"], r["instrument_uid"])].append(str(r["parcel_uid"]))
    paid = search.released_docs(con, uids)
    for r in mine:
        k = (r["source_id"], r["instrument_uid"])
        r.update(parties=sides[k], parcels=lots[k],
                 released=is_paid(r, paid),
                 group=group_of(r["doc_type"], r["roles"]))  # fmt: skip
    return mine, total


def is_paid(d: Mapping[str, Any], paid: set[tuple[str, str]]) -> bool:
    """A recorded release cites the paper, or the record itself says satisfied."""
    return (d["source_id"], d["instrument_uid"]) in paid or str(d["doc_type_raw"] or "").endswith(
        "(satisfied)"
    )


def group_of(doc_type: str | None, roles: Iterable[str]) -> str:
    """Where a paper goes on a name's page: a debt this name owes, one it is owed, a loan, a
    payoff, a deed or something else. A role the county does not print stays 'other side'."""
    side = set(roles)
    if doc_type in DEBT_TYPES:
        if side & set(OWES):
            return "owes"
        return "is_owed" if side & set(HOLDS) else "debt_unknown_side"
    if doc_type in LOANS:
        return "loan"
    if doc_type in ("RELEASE", "PARTIAL_RELEASE", "SATISFACTION"):
        return "payoff"
    return "deed" if doc_type == "DEED" else "other"


def person(con: duckdb.DuckDBPyConnection, key: str,
           county: str | None = None) -> dict[str, Any] | None:  # fmt: skip
    """Everything under exactly one name (name_key): properties, papers by kind, addresses, and
    linked names. Records of one name can be different people: nothing here is merged."""
    where, params = "name_key = ?", [key]
    if county:
        where += " AND left(jurisdiction, 5) = ?"
        params.append(county)
    recs = _rows(con, f"""
        SELECT source_id, party_id, raw_name, party_kind, left(jurisdiction, 5) AS fips,
               address_id, name_flag
        FROM names WHERE {where} {not_restricted("source_id")}
        ORDER BY source_id, party_id""", params)  # noqa: S608  # fmt: skip
    if not recs or search.suppressed(recs[0]["raw_name"], search.suppression_keys()):
        return None
    refs = [(str(r["source_id"]), str(r["party_id"])) for r in recs]
    uids = owned_by(con, [f"{s}:{p}" for s, p in refs])
    papers, total = papers_of(con, refs)
    places = search.addresses_by_id(con, {r["address_id"] for r in recs})
    return {
        "key": key, "name": Counter(r["raw_name"] for r in recs).most_common(1)[0][0],
        "printed": sorted({r["raw_name"] for r in recs}), "records": len(recs),
        "counties": sorted({r["fips"] for r in recs if r["fips"]}),
        "flag": next((r["name_flag"] for r in recs if r["name_flag"]), None),
        "properties": brief(con, uids[:MAX_PAPERS]), "properties_total": len(uids),
        "papers": papers, "papers_total": total,
        "addresses": sorted({mail_of(a) for a in places.values()} - {""}),
        "linked": linked(con, key, papers, uids, set(places)),
    }  # fmt: skip


def linked(con: duckdb.DuckDBPyConnection, key: str, papers: list[dict[str, Any]],
           uids: list[str], places: set[str]) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """Names tied to this one: owning a property with it, on the same paper (lenders, creditors
    and trustees left out: they are on everybody's), and at the same mailing address."""
    out: dict[str, list[dict[str, Any]]] = {"owner": [], "paper": [], "address": []}
    if uids:
        out["owner"] = _rows(con, f"""
            SELECT n.name_key, mode(n.raw_name) AS raw_name, count(DISTINCT o.parcel_uid) AS n
            FROM owners o JOIN names n USING (source_id, party_id)
            WHERE list_contains(?, o.parcel_uid) AND n.name_key <> ? AND n.name_flag IS NULL
              {not_restricted("n.source_id")}
            GROUP BY 1 ORDER BY n DESC, raw_name LIMIT {MAX_LINKED}""", [uids, key])  # noqa: S608  # fmt: skip
    on = Counter({(p["name_key"], p["raw_name"]): 0 for d in papers for p in d["parties"]})
    for d in papers:
        for k, raw in {(p["name_key"], p["raw_name"]) for p in d["parties"]
                       if p["name_key"] and p["name_key"] != key
                       and p["role"] not in search.HUB_ROLES}:  # fmt: skip
            on[(k, raw)] += 1
    by_key: dict[str, dict[str, Any]] = {}
    for (k, raw), n in sorted(on.items(), key=lambda x: (-x[1], str(x[0][1]))):
        if n:
            r = by_key.setdefault(k, {"name_key": k, "raw_name": raw, "n": 0})
            r["n"] += n
    out["paper"] = sorted(by_key.values(), key=lambda r: (-r["n"], r["raw_name"]))[:MAX_LINKED]
    if places:
        out["address"] = _rows(con, f"""
            SELECT name_key, mode(raw_name) AS raw_name, count(DISTINCT source_id) AS n
            FROM names WHERE list_contains(?, address_id) AND name_key <> ?
              AND name_flag IS NULL {not_restricted("source_id")}
            GROUP BY 1 ORDER BY n DESC, raw_name LIMIT {MAX_LINKED}""",  # noqa: S608
                               [sorted(places), key])  # fmt: skip
    hidden = search.suppression_keys()
    return {k: [r for r in v if not search.suppressed(r["raw_name"], hidden)]
            for k, v in out.items()}  # fmt: skip


def parcel(con: duckdb.DuckDBPyConnection, uid: str) -> dict[str, Any] | None:
    """One parcel: what each source says of it, the papers and lists that print its number, and
    the debts and loans recorded under an owner's name elsewhere, each graded."""
    found = search.show_parcel(con, uid)
    if not found:
        return None
    first = found[0]
    owners = {o["ref"]: o for r in found for o in r["owners"]}
    keys = {(r["source_id"], r["party_id"]): r for r in search._named(
        con, [tuple(ref.split(":", 1)) for ref in owners],
        "source_id, party_id, name_key, name_flag, address_id")}  # fmt: skip
    mail = search.addresses_by_id(con, (k["address_id"] for k in keys.values()))
    for ref, o in owners.items():
        got = keys.get(tuple(ref.split(":", 1)), {})
        o["name_key"], o["name_flag"] = got.get("name_key"), got.get("name_flag")
        o["mail"] = mail_of(mail.get(got.get("address_id") or ""))
    on_it = {(d["source_id"], d["instrument_uid"]): d for r in found for d in r["documents"]}
    papers = sorted(on_it.values(), key=lambda d: d["recorded_on"] or date.min, reverse=True)
    late = {(t["source_id"], t["certificate_no"], t["status_raw"], t["observed_on"]): t
            for r in found for t in r.get("tax_delinquency", [])}  # fmt: skip
    return {
        "uid": first["parcel_uid"], "records": found, "owners": list(owners.values()),
        "line1": next((r["situs_line1"] for r in found if r["situs_line1"]), None),
        "city": next((r["situs_city"] for r in found if r["situs_city"]), None),
        "zip5": next((r["situs_zip"] for r in found if r["situs_zip"]), None),
        "papers": papers, "tax_lists": list(late.values()),
        "same_name": same_name_debts(con, list(owners.values()), set(on_it)),
    }  # fmt: skip


def same_name_debts(
    con: duckdb.DuckDBPyConnection, owners: list[dict[str, Any]], skip: set[tuple[str, str]]
) -> dict[str, Any]:
    """Debts and loans recorded under an owner's exact name and not already on the parcel, newest
    first, each with its identity grade. Flagged and one-word names are not looked up."""
    use = {o["name_key"]: o for o in owners
           if o["name_key"] and " " in o["name_key"] and not o["name_flag"]}  # fmt: skip
    if not use:
        return {"rows": [], "total": 0, "payoffs": 0}
    hits = _rows(con, f"""
        SELECT n.name_key, n.source_id, n.party_id, ip.instrument_uid, ip.role, i.doc_type,
               i.doc_type_raw, i.recorded_on, i.amount, left(n.jurisdiction, 5) AS fips
        FROM names n JOIN instrument_parties ip USING (source_id, party_id)
        JOIN instruments i USING (source_id, instrument_uid)
        WHERE list_contains(?, n.name_key) {not_restricted("n.source_id")}
          AND (i.doc_type IN {DEBT_TYPES} AND ip.role IN {tuple(OWES)}
               OR i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
                  AND ip.role IN {(*OWES, "grantor")}
               OR i.doc_type IN ('RELEASE', 'PARTIAL_RELEASE') AND ip.role NOT IN {tuple(HOLDS)})
        ORDER BY i.recorded_on DESC NULLS LAST, ip.instrument_uid, n.party_id""",  # noqa: S608
                 [list(use)])  # fmt: skip
    payoffs = {(h["source_id"], h["instrument_uid"]) for h in hits if "RELEASE" in h["doc_type"]}
    debts = {(h["source_id"], h["instrument_uid"]): h for h in reversed(hits)
             if "RELEASE" not in h["doc_type"]
             and (h["source_id"], h["instrument_uid"]) not in skip}  # fmt: skip
    rows = list(reversed(debts.values()))[:MAX_GRADED]
    refs = {f"{h['source_id']}:{h['party_id']}" for h in rows} | {o["ref"] for o in use.values()}
    names = search.pair_names(con, refs)
    paid = search.released_docs(con, {h["instrument_uid"] for h in rows})
    for h in rows:
        o = use[h["name_key"]]
        g = search.grade_pair(con, f"{h['source_id']}:{h['party_id']}", o["ref"], names)
        h.update(grade=g["grade"], why=g["rule"], owner=o["raw_name"],
                 released=is_paid(h, paid))  # fmt: skip
    return {"rows": rows, "total": len(debts), "payoffs": len(payoffs)}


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
    """Per county of the states in the index: properties, recorded papers (how many print a parcel
    number, first and last date) and tax lists; what the index holds none of; and each source's
    age. A county with nothing is listed as not held."""
    held = con.execute("SELECT DISTINCT state FROM sources WHERE state IS NOT NULL ORDER BY 1")
    states = [str(r[0]) for r in held.fetchall()]
    table: dict[str, dict[str, Any]] = {
        c.fips5: {"fips": c.fips5, "county": c.name, "state": c.state, "properties": 0,
                  "addressed": 0,
                  "papers": 0, "on_parcel": 0, "first": None, "last": None, "lists": 0,
                  "sources": set()}
        for c in counties() if c.state in states}  # fmt: skip
    for f, n, at, sids in con.execute("""
        SELECT left(parcel_uid, 5), count(DISTINCT parcel_uid),
               count(DISTINCT parcel_uid) FILTER (situs_address_id IS NOT NULL),
               list(DISTINCT source_id)
        FROM parcels GROUP BY 1""").fetchall():  # fmt: skip
        if f in table:
            table[f]["properties"], table[f]["addressed"] = int(n), int(at)
            table[f]["sources"] |= set(sids)
    for f, sid, n, tied, lo, hi, listed in con.execute(f"""
        WITH place AS (SELECT source_id, instrument_uid, min(left(jurisdiction, 5)) AS fips
                       FROM instrument_parties JOIN names USING (source_id, party_id)
                       GROUP BY 1, 2),
             tied AS (SELECT DISTINCT source_id, instrument_uid FROM instrument_parcels)
        SELECT p.fips, i.source_id, count(*), count(t.instrument_uid),
               min(i.recorded_on), max(i.recorded_on),
               contains(i.source_id, 'recorder') AS book
        FROM instruments i JOIN place p USING (source_id, instrument_uid)
        LEFT JOIN tied t USING (source_id, instrument_uid)
        WHERE true {not_restricted("i.source_id")} GROUP BY ALL""").fetchall():  # noqa: S608  # fmt: skip
        if f not in table:
            continue
        c = table[f]
        c["sources"].add(sid)
        if listed:
            c["papers"] += int(n)
            c["on_parcel"] += int(tied)
            c["first"] = min(filter(None, (c["first"], lo)), default=None)
            c["last"] = max(filter(None, (c["last"], hi)), default=None)
        else:
            c["lists"] += int(n)
    empty = [label for label, t in (("court cases", "cases"), ("business registrations",
             "businesses"), ("bankruptcies", "bankruptcies"))
             if not con.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone()]  # noqa: S608  # fmt: skip
    for c in table.values():
        ages = [read[s]["last"] for s in c["sources"] if s in read]
        c["oldest_read"], c["newest_read"] = min(ages, default=None), max(ages, default=None)
        c["sources"] = sorted(c["sources"])
    made = con.execute("SELECT max(indexed_at)::DATE FROM sources").fetchone()
    return {"states": states, "counties": sorted(table.values(), key=lambda c: c["fips"]),
            "missing": empty, "made": made[0] if made else None,
            "suppression": search.suppression_keys() is not None}  # fmt: skip
