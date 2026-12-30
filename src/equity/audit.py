"""The accuracy audit: expected answers worked out from the original public records, without
this repository's index or matcher, compared field by field with what the software answers.

    uv run python -m equity.audit derive <cases.yaml>     # expected answers, public records
    uv run python -m equity.audit_software run <cases.yaml>   # the software's answers
    uv run python -m equity.audit report <cases.yaml> ...     # score per kind, leaks ranked

Cases live in a private session folder (data/derived/audit_<label>/cases/*.yaml, git-ignored:
real names). Each case: id, kind (title, judgment, mortgage, identity, lien_order, bankruptcy,
tax_sale, clean), state, subject (parcel, name or record), `expected` (with the public pages
or API queries it came from and the date read), `software` (filled by `run`), and `result`:
match, miss or unverifiable, with a miss tagged missing_data, wrong_match or wrong_rule, and a
`question` where the answer needs a legal rule no one has approved.

The derivers here read each source's own public service directly (data.cityofnewyork.us:
ACRIS, PLUTO, OATH; data.ny.gov: tax warrants, active corporations; phl.carto.com:
Philadelphia deeds and OPA; CourtListener's free dockets), with their own rules written below.
They never call the index, the adapters or the matcher, so a difference is a difference between
the record and the software. One exception, for lookup only: the index keeps a warrant as a
hash of its number, so warrant_by_uid hashes candidate numbers with the same stable_id to find
which source row a case is about; nothing in the expected answer comes from it.
Deterministic: no model, no score made up; a record that cannot be read is
`unverifiable`, never guessed.

NYC expected-answer rules (audit rules, version 1; they read ACRIS's own code table, class and
description, not the repository's config):
  deed           codes DEED, DEEDO, DEEDP, "DEED, RC", "DEED, LE", CORRD, IDED (TODD excluded:
                 a transfer-on-death deed conveys nothing until death).
  owners         the party-2 names (grantees) of the latest deed by recorded date.
  mortgage       codes MTGE, M&CON, CMTG, MMTG.
  satisfied      a SAT document cites it (cross-reference by document id, CRFN, or reel and
                 page), or it
                 is cited by an AGMT / M&CON consolidation that a SAT cites.
                 Before 2003 ACRIS's open data often has no cross-reference to cite, so a
                 mortgage recorded before 2003 with no satisfaction found is `not_shown`
                 (unverifiable from the open data), never `open`.
  holder         party 2 of the latest ASST citing it (or citing its consolidation); else its
                 party 2 (the lender).
  federal lien   codes FL, FTL; released when an RFL, RFTL or WFL cites it.
  tax lien sold  code TLS (tax lien sale certificate); holder its party 2; discharged when a DTL
                 cites it, or (no citation) when a DTL is recorded on the lot after it.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

KINDS: dict[str, int] = {
    "title": 100,
    "judgment": 100,
    "mortgage": 100,
    "identity": 100,
    "lien_order": 50,
    "bankruptcy": 50,
    "tax_sale": 50,
    "clean": 50,
    "coverage": 20,
    "county_roll": 50,
    "chain_gaps": 20,
    "currency": 20,
}
TAGS = ("missing_data", "wrong_match", "wrong_rule")
# match: right. miss: wrong (every difference is listed in result.misses). unknown: the
# software gives no answer and the data it holds cannot tell. unknown_had_data: it gives no
# answer though the data it holds would tell. unverifiable: the public record itself cannot
# tell ("cannot be known"), never counted as right.
RESULTS = ("match", "miss", "unknown", "unknown_had_data", "unverifiable")
AUDIT_RULES_VERSION = "2"

NYC = "https://data.cityofnewyork.us/resource/"
ACRIS = {
    "master": "bnx9-e6tj",
    "parties": "636b-3b5g",
    "legals": "8h5j-fqxa",
    "references": "pwkr-dpni",
}
DEEDS = {"DEED", "DEEDO", "DEEDP", "DEED, RC", "DEED, LE", "CORRD", "IDED"}
MORTGAGES = {"MTGE", "M&CON", "CMTG", "MMTG"}
CONSOLIDATIONS = {"AGMT", "M&CON"}
SATISFACTIONS = {"SAT"}
ASSIGNMENTS = {"ASST"}
FED_LIENS = {"FL", "FTL"}
FED_RELEASES = {"RFL", "RFTL", "WFL"}
TAX_LIEN_CERTS = {"TLS"}
TAX_LIEN_DISCHARGES = {"DTL"}
BOROUGHS = {"36061": "1", "36005": "2", "36047": "3", "36081": "4", "36085": "5"}

Getter = Callable[[str], Any]


def _pace(url: str, pause: float, lock_dir: Path) -> None:
    """At most one request per `pause` seconds to a host, across every process on the machine
    (a lock file per host holds the time of the last request)."""
    host = urllib.parse.urlparse(url).netloc
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / f"pace-{host}").open("a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.seek(0)
        last = float(fh.read().strip() or 0)
        wait = last + pause - time.time()
        if wait > 0:
            time.sleep(wait)
        fh.seek(0)
        fh.truncate()
        fh.write(str(time.time()))
        fh.flush()
        fcntl.flock(fh, fcntl.LOCK_UN)


def http_json(url: str, pause: float = 1.1, lock_dir: Path | None = None) -> Any:
    """GET a JSON answer, at most one request a second to each host (data.cityofnewyork.us and
    data.ny.gov ask for a crawl delay of 1 in robots.txt), shared by every process."""
    _pace(url, pause, lock_dir or CACHE)
    req = urllib.request.Request(url, headers={"User-Agent": "equity-audit/1"})  # noqa: S310
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 - fixed https hosts
        return json.loads(r.read())


CACHE = Path("data/derived/audit_cache")


def cached(get: Getter, cache: Path = CACHE) -> Getter:
    """Each answer kept on disk by its URL (git-ignored), so rules can be applied again to the
    rows read, without reading them again."""

    def fetch(url: str) -> Any:
        f = cache / (hashlib.sha256(url.encode()).hexdigest() + ".json")
        if f.exists():
            return json.loads(f.read_text())
        got = get(url)
        cache.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(got))
        return got

    return fetch


def soql(
    dataset: str, where: str, get: Getter, limit: int = 5000, base: str = ""
) -> list[dict[str, Any]]:
    url = (
        (base or NYC)
        + dataset
        + ".json?"
        + urllib.parse.urlencode({"$where": where, "$limit": limit})
    )
    rows = get(url)
    if not isinstance(rows, list):
        raise ValueError(f"{dataset}: not a row list")
    return rows


def _in(values: Iterable[str]) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in sorted(set(values)))


def _chunks(xs: list[str], n: int = 80) -> Iterable[list[str]]:
    for i in range(0, len(xs), n):
        yield xs[i : i + n]


def nyc_documents(boro: str, block: int, lot: int, get: Getter) -> dict[str, Any]:
    """Every ACRIS document indexed against one borough-block-lot, with its parties and
    cross-references, read from the city's open data."""
    legals = soql(ACRIS["legals"], f"borough='{boro}' AND block='{block}' AND lot='{lot}'", get)
    ids = sorted({r["document_id"] for r in legals})
    master: dict[str, dict[str, Any]] = {}
    parties: dict[str, list[dict[str, Any]]] = defaultdict(list)
    refs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for part in _chunks(ids):
        for r in soql(ACRIS["master"], f"document_id in ({_in(part)})", get):
            master[r["document_id"]] = r
        for r in soql(ACRIS["parties"], f"document_id in ({_in(part)})", get):
            parties[r["document_id"]].append(r)
        for r in soql(ACRIS["references"], f"document_id in ({_in(part)})", get):
            refs[r["document_id"]].append(r)
    return {"ids": ids, "master": master, "parties": dict(parties), "refs": dict(refs)}


def _cites(refs: list[dict[str, Any]], target: Mapping[str, Any]) -> bool:
    crfn = (target.get("crfn") or "").strip()
    reel = (
        (target.get("reel_yr") or "").strip(),
        (target.get("reel_nbr") or "").strip(),
        (target.get("reel_pg") or "").strip(),
    )
    doc = (target.get("document_id") or "").strip()
    for r in refs:
        if doc and (r.get("reference_by_doc_id") or "").strip() == doc:
            return True
        if crfn and (r.get("reference_by_crfn_") or "").strip() == crfn:
            return True
        got = (
            (r.get("reference_by_reel_year") or "").strip(),
            (r.get("reference_by_reel_nbr") or "").strip(),
            (r.get("reference_by_reel_page") or "").strip(),
        )
        if all(reel) and got == reel and reel != ("0", "0", "0"):
            return True
    return False


def _names(parties: list[dict[str, Any]], party_type: str) -> list[str]:
    return sorted(
        {
            " ".join((p.get("name") or "").split())
            for p in parties
            if str(p.get("party_type")) == party_type and (p.get("name") or "").strip()
        }
    )


def nyc_expected(docs: Mapping[str, Any]) -> dict[str, Any]:
    """The audit rules above applied to one lot's ACRIS documents."""
    master: dict[str, dict[str, Any]] = docs["master"]
    parties: dict[str, list[dict[str, Any]]] = docs["parties"]
    refs: dict[str, list[dict[str, Any]]] = docs["refs"]
    by_code: dict[str, list[str]] = defaultdict(list)
    for d, m in master.items():
        by_code[m.get("doc_type") or ""].append(d)

    def on(d: str) -> str:
        return str(master[d].get("recorded_datetime") or "")

    deeds = sorted((d for c in DEEDS for d in by_code.get(c, [])), key=on)
    owners = _names(parties.get(deeds[-1], []), "2") if deeds else []
    sats = [d for c in SATISFACTIONS for d in by_code.get(c, [])]
    consol = [d for c in CONSOLIDATIONS for d in by_code.get(c, [])]
    assigns = sorted((d for c in ASSIGNMENTS for d in by_code.get(c, [])), key=on)

    def satisfied(d: str) -> bool:
        return any(_cites(refs.get(s, []), master[d]) for s in sats)

    mortgages = []
    for d in sorted((d for c in MORTGAGES for d in by_code.get(c, [])), key=on):
        into = [c for c in consol if c != d and _cites(refs.get(c, []), master[d])]
        sat = satisfied(d) or any(satisfied(c) for c in into)
        cited = {d, *into}
        holder_doc = next(
            (
                a
                for a in reversed(assigns)
                if any(_cites(refs.get(a, []), master[x]) for x in cited)
            ),
            None,
        )
        holder = (
            _names(parties.get(holder_doc, []), "2")
            if holder_doc
            else _names(parties.get(d, []), "2")
        )
        mortgages.append(
            {
                "document_id": d,
                "doc_type": master[d].get("doc_type"),
                "recorded": on(d)[:10],
                "amount": master[d].get("document_amt"),
                "borrowers": _names(parties.get(d, []), "1"),
                "lender": _names(parties.get(d, []), "2"),
                "consolidated_into": into,
                "status": ("satisfied" if sat else "open" if on(d)[:4] >= "2003" else "not_shown"),
                "holder": holder,
                "holder_from": holder_doc or d,
            }
        )
    rel = [d for c in FED_RELEASES for d in by_code.get(c, [])]
    liens = [
        {
            "document_id": d,
            "doc_type": master[d].get("doc_type"),
            "recorded": on(d)[:10],
            "debtors": _names(parties.get(d, []), "1"),
            "status": (
                "released" if any(_cites(refs.get(r, []), master[d]) for r in rel) else "open"
            ),
        }
        for d in sorted((d for c in FED_LIENS for d in by_code.get(c, [])), key=on)
    ]
    dtl = sorted((d for c in TAX_LIEN_DISCHARGES for d in by_code.get(c, [])), key=on)
    tls = []
    for d in sorted((d for c in TAX_LIEN_CERTS for d in by_code.get(c, [])), key=on):
        dtl_cites = [x for x in dtl if _cites(refs.get(x, []), master[d])]
        after = [x for x in dtl if on(x) > on(d)]
        tls.append(
            {
                "document_id": d,
                "recorded": on(d)[:10],
                "amount": master[d].get("document_amt"),
                "holder": _names(parties.get(d, []), "2"),
                "owners_named": _names(parties.get(d, []), "1"),
                "status": "discharged_cited"
                if dtl_cites
                else "discharged_after"
                if after
                else "open",
            }
        )
    return {
        "rules_version": AUDIT_RULES_VERSION,
        "tax_lien_certificates": tls,
        "documents": len(master),
        "last_deed": deeds[-1] if deeds else None,
        "owners": owners,
        "mortgages": mortgages,
        "federal_liens": liens,
    }


# NY judgments (tax warrants, docketed as judgments): audit rules, version 1.
#   record     the warrant as data.ny.gov serves it now (v7ua-z23v): debtors, address, amount,
#              filed, satisfied, vacated and expiry dates.
#   status     satisfied when a satisfaction date is given, vacated when a vacate date is,
#              expired when the expiry date has passed; a warrant still listed as Added or
#              Updated carries no closing date and is open. ("Enforceable" past that is
#              a legal question, listed, not decided.)
#   property   the tax lot at the debtor's address: PLUTO (64uk-42ks) rows in the debtor's ZIP
#              whose address is the same house number and street (STREET = ST, AVENUE = AVE,
#              ...); the debtor owns it when a debtor name has the same words (any order,
#              punctuation dropped) as a grantee of the lot's latest ACRIS deed.
NYS = "https://data.ny.gov/resource/"
WARRANTS = "v7ua-z23v"
PLUTO = "64uk-42ks"
NYC_COUNTIES = {"NEW YORK": "1", "BRONX": "2", "KINGS": "3", "QUEENS": "4", "RICHMOND": "5"}
STREET_WORDS = {
    "STREET": "ST",
    "AVENUE": "AVE",
    "ROAD": "RD",
    "PLACE": "PL",
    "BOULEVARD": "BLVD",
    "DRIVE": "DR",
    "LANE": "LN",
    "COURT": "CT",
    "TERRACE": "TER",
    "PARKWAY": "PKWY",
    "EAST": "E",
    "WEST": "W",
    "NORTH": "N",
    "SOUTH": "S",
    "AVENUE,": "AVE",
}


def words(name: str | None) -> str:
    """A name's distinct words, sorted, punctuation dropped: the audit's own comparison."""
    out = "".join(ch if ch.isalnum() else " " for ch in (name or "").upper())
    return " ".join(sorted(set(out.split())))


def street(addr: str | None) -> str:
    t = "".join(ch if ch.isalnum() else " " for ch in (addr or "").upper()).split()
    t = [STREET_WORDS.get(w, w) for w in t]
    t = [
        w[:-2] if len(w) > 2 and w[:-2].isdigit() and w[-2:] in ("ST", "ND", "RD", "TH") else w
        for w in t
    ]
    return " ".join(t)


def warrant_status(w: Mapping[str, Any], today: str) -> str:
    """The source's own closing dates first. A warrant the source still lists as Added or
    Updated carries none of them (the expiry date is filled only when it closes by expiring):
    open. Closed with no date given: closed_unstated."""
    if w.get("warrant_satisfaction_date"):
        return "satisfied"
    if w.get("warrant_vacate_date"):
        return "vacated"
    exp = (w.get("warrant_expiration_date") or "")[:10]
    if exp:
        return "expired" if exp <= today else "open"
    return "closed_unstated" if w.get("status_code") == "Closed" else "open"


def nyc_warrant_expected(warrant_id: str, get: Getter, today: str) -> dict[str, Any]:
    url = NYS + WARRANTS + ".json?" + urllib.parse.urlencode({"warrant_id": warrant_id})
    rows = get(url)
    if not rows:
        return {"unreachable": "warrant not served"}
    w = rows[0]
    debtors = [
        w[k]
        for k in ("debtor_name_1", "debtor_name_2", "debtor_name_3", "debtor_name_4")
        if w.get(k)
    ]
    out: dict[str, Any] = {
        "rules_version": AUDIT_RULES_VERSION,
        "warrant_id": warrant_id,
        "debtors": debtors,
        "amount": w.get("warrant_filed_amount"),
        "filed": (w.get("warrant_filed_date") or "")[:10],
        "status": warrant_status(w, today),
        "satisfied": (w.get("warrant_satisfaction_date") or "")[:10] or None,
        "expires": (w.get("warrant_expiration_date") or "")[:10] or None,
        "county": w.get("county_code"),
        "lots": [],
        "owns": False,
    }
    zip5 = (w.get("zip_code") or "")[:5]
    lines = [street(w.get(k)) for k in ("debtor_address_1", "debtor_address_2")]
    line = next((x for x in lines if x and x.split()[0][:1].isdigit()), "")
    if not zip5 or not line or not line.split()[0][:1].isdigit():
        out["property_basis"] = "no street address with a house number"
        return out
    house = line.split()[0]
    cand = soql(PLUTO, f"zipcode='{zip5}' AND starts_with(address, '{house} ')", get, 500)
    keys = {words(d) for d in debtors}
    for r in cand:
        if street(r.get("address")) != line:
            continue
        boro, block, lot = str(r.get("borocode")), int(float(r["block"])), int(float(r["lot"]))
        docs = nyc_documents(boro, block, lot, get)
        exp = nyc_expected(docs)
        owns = bool(keys & {words(o) for o in exp["owners"]})
        out["lots"].append(
            {"bbl": f"{boro}-{block}-{lot}", "owns": owns, "last_deed": exp["last_deed"]}
        )
        out["owns"] = out["owns"] or owns
    out["property_basis"] = "PLUTO address in ZIP, latest ACRIS deed"
    return out


# Philadelphia (Department of Records, rtt_summary; OPA, opa_properties_public; phl.carto.com):
# audit rules, version 1.
#   deed        document types containing DEED (DEED, MISCELLANEOUS DEED, SHERIFF'S DEED, DEED LAND
#               BANK, DEED - DECEASED, ...); owners are the grantees of the latest by recording.
#   mortgage    MORTGAGE. Satisfactions here cite no mortgage, so each SATISFACTION /
#               SATISFACTION OF MORTGAGE / RELEASE OF MORTGAGE recorded on the parcel, in
#               recording order, closes ONE mortgage: the one recorded on or before it, not yet
#               closed, whose lender or a later assignee it names as grantor (the words of one
#               are all in the other). That one is satisfied_by_name. When several fit, the
#               satisfaction cannot say which it paid: each of them is unclear (version 2; in
#               version 1 one satisfaction closed every loan of that lender). With no fitting
#               satisfaction: open when no satisfaction is recorded on the parcel after it,
#               unclear otherwise. A rule of this audit, not a citation.
#   holder      the grantee of the latest ASSIGNMENT OF MORTGAGE on the parcel after it whose
#               grantor's words match the lender's (or the previous assignee's); else the lender.
#   opa_owner   owner_1 / owner_2 on the city's property file today.
PHL = "https://phl.carto.com/api/v2/sql?"
SATS = {"SATISFACTION", "SATISFACTION OF MORTGAGE", "RELEASE OF MORTGAGE"}


def carto(sql: str, get: Getter) -> list[dict[str, Any]]:
    got = get(PHL + urllib.parse.urlencode({"q": sql}))
    rows = got.get("rows") if isinstance(got, dict) else None
    if rows is None:
        raise ValueError(f"carto: {str(got)[:200]}")
    return list(rows)


def _split(names: str | None) -> list[str]:
    return [" ".join(n.split()) for n in (names or "").split(";") if n.strip()]


def _same(a: str, b: str) -> bool:
    wa, wb = set(words(a).split()), set(words(b).split())
    return bool(wa and wb) and (wa <= wb or wb <= wa)


def phl_expected(opa: str, get: Getter) -> dict[str, Any]:
    if not opa.isdigit():
        raise ValueError("opa account is digits")
    # opa is digits only (checked above)
    rows = carto(
        "select document_id, record_id, document_type, recording_date, document_date, "  # noqa: S608
        "grantors, "
        f"grantees, total_consideration from rtt_summary where opa_account_num = '{opa}' "
        "order by recording_date, record_id",
        get,
    )
    opa_rows = carto(
        "select owner_1, owner_2, market_value, market_value_date, homestead_exemption, "  # noqa: S608
        f"sale_date, location from opa_properties_public where parcel_number = '{opa}'",
        get,
    )

    def kind(r: Mapping[str, Any]) -> str:
        return str(r.get("document_type") or "").strip().upper()

    def day(r: Mapping[str, Any]) -> str:
        return str(r.get("recording_date") or "")[:10]

    deeds = [r for r in rows if "DEED" in kind(r)]
    mortgages = [r for r in rows if kind(r) == "MORTGAGE"]
    holders_of: dict[int, list[str]] = {}
    for i, m in enumerate(mortgages):
        holders = _split(m.get("grantees"))
        for a in [r for r in rows if day(r) >= day(m) and r is not m and "ASSIGNMENT" in kind(r)]:
            if any(_same(g, h) for g in _split(a.get("grantors")) for h in holders):
                holders = _split(a.get("grantees")) or holders
        holders_of[i] = holders
    closed_by: dict[int, Any] = {}
    unclear: set[int] = set()
    for sat in [r for r in rows if kind(r) in SATS]:
        fits = [i for i, m in enumerate(mortgages)
                if i not in closed_by and day(m) <= day(sat)
                and any(_same(g, n) for g in _split(sat.get("grantors"))
                        for n in set(_split(m.get("grantees"))) | set(holders_of[i]))]  # fmt: skip
        if len(fits) == 1:
            closed_by[fits[0]] = sat.get("document_id")
            unclear.discard(fits[0])
        else:
            unclear.update(fits)
    out_m = []
    for i, m in enumerate(mortgages):
        sats_after = [r for r in rows if kind(r) in SATS and day(r) >= day(m)]
        status = (
            "satisfied_by_name"
            if i in closed_by
            else "unclear"
            if i in unclear or sats_after
            else "open"
        )
        out_m.append(
            {
                "document_id": m.get("document_id"),
                "record_id": m.get("record_id"),
                "recorded": day(m),
                "borrowers": _split(m.get("grantors")),
                "lender": _split(m.get("grantees")),
                "holder": holders_of[i],
                "status": status,
                "satisfied_by": closed_by.get(i),
            }
        )
    o = opa_rows[0] if opa_rows else {}
    return {
        "rules_version": AUDIT_RULES_VERSION,
        "documents": len(rows),
        "last_deed": deeds[-1].get("document_id") if deeds else None,
        "last_deed_type": kind(deeds[-1]) if deeds else None,
        "last_deed_recorded": day(deeds[-1]) if deeds else None,
        "owners": _split(deeds[-1].get("grantees")) if deeds else [],
        "opa_owners": [x for x in (o.get("owner_1"), o.get("owner_2")) if x],
        "market_value": o.get("market_value"),
        "market_value_date": o.get("market_value_date"),
        "homestead": o.get("homestead_exemption"),
        "mortgages": out_m,
    }


# NYC OATH docketed judgments (jz4z-kudi): audit rules, version 1.
#   unpaid      balance_due > 0 and the hearing status is not PAID IN FULL or WRITTEN OFF;
#               written_off and paid are reported as such.
#   property    the violation location's lot (borough, block, lot), and whether the respondent
#               owns it: a grantee of the lot's latest ACRIS deed has the same words as the
#               respondent's name. A one-word respondent (a person's surname only, as the city
#               publishes people since May 2026) can never be matched: `surname_only`.
OATH = "jz4z-kudi"


def oath_expected(ticket: str, get: Getter) -> dict[str, Any]:
    rows = soql(OATH, f"ticket_number = '{ticket.replace(chr(39), '')}'", get, 5)
    if not rows:
        return {"unreachable": "ticket not served"}
    r = rows[0]
    bal = float(r.get("balance_due") or 0)
    hs = (r.get("hearing_status") or "").upper()
    status = (
        "written_off"
        if "WRITTEN OFF" in hs
        else "paid"
        if "PAID IN FULL" in hs or bal <= 0
        else "unpaid"
    )
    name = " ".join((r.get("respondent_last_name") or "").split())
    out: dict[str, Any] = {
        "rules_version": AUDIT_RULES_VERSION,
        "ticket": ticket,
        "respondent": name,
        "surname_only": len(name.split()) == 1,
        "docketed": (r.get("date_judgment_docketed") or "")[:10],
        "balance_due": bal,
        "hearing_status": hs,
        "status": status,
        "agency": r.get("issuing_agency"),
        "lot": None,
        "owns": None,
    }
    boro = {
        "MANHATTAN": "1",
        "BRONX": "2",
        "BROOKLYN": "3",
        "QUEENS": "4",
        "STATEN IS": "5",
        "STATEN ISLAND": "5",
    }.get((r.get("violation_location_borough") or "").upper().strip())
    blk, lot = r.get("violation_location_block_no"), r.get("violation_location_lot_no")
    if not (boro and blk and lot and str(blk).strip().isdigit() and str(lot).strip().isdigit()):
        out["property_basis"] = "no violation lot given"
        return out
    b, lo = int(str(blk).strip()), int(str(lot).strip())
    exp = nyc_expected(nyc_documents(boro, b, lo, get))
    out["lot"] = f"{boro}-{b}-{lo}"
    out["lot_owners"] = exp["owners"]
    out["owns"] = None if out["surname_only"] else words(name) in {words(o) for o in exp["owners"]}
    out["property_basis"] = "violation lot, latest ACRIS deed"
    return out


# Clean people (audit rules, version 1): a person who took a NYC deed, checked for debts in the
# free public sources this audit can read. Debts looked for, by the person's name words (every
# word of the name in the record's name, punctuation dropped):
#   NYS tax warrants (data.ny.gov v7ua-z23v) not satisfied or vacated, any county;
#   ACRIS documents naming them as party 1 with codes FL, FTL, JUDG, LOCC (federal liens,
#   judgments, condo common-charge liens) and no release citing them;
#   OATH docketed judgments with a balance due at a lot they own (OATH names a person by
#   surname only since May 2026, so only the lot can tie one to them).
# `clean` when none is found. Bankruptcy is not looked up (CourtListener budget): stated, not
# assumed. Courts' money judgments in NY are docketed with county clerks, not online for free:
# not looked up.
CLEAN_CODES = {"FL", "FTL", "JUDG", "LOCC"}


def _like_all(field: str, ws: list[str]) -> str:
    return " AND ".join(f"upper({field}) like '%{w}%'" for w in ws)


def clean_expected(name: str, bbl: str, get: Getter) -> dict[str, Any]:
    ws = [w for w in words(name).split() if len(w) > 1 and w.isalpha()]
    if len(ws) < 2:
        return {"unreachable": "name has fewer than two words"}
    key = words(name)
    found: list[dict[str, Any]] = []
    for k in ("debtor_name_1", "debtor_name_2"):
        url = (
            NYS
            + WARRANTS
            + ".json?"
            + urllib.parse.urlencode({"$where": _like_all(k, ws), "$limit": 200})
        )
        for w in get(url):
            if set(key.split()) <= set(words(w.get(k)).split()) and not (
                w.get("warrant_satisfaction_date") or w.get("warrant_vacate_date")
            ):
                found.append(
                    {
                        "source": "nys_tax_warrant",
                        "id": w.get("warrant_id"),
                        "name": w.get(k),
                        "filed": (w.get("warrant_filed_date") or "")[:10],
                        "status": warrant_status(w, datetime.now(UTC).date().isoformat()),
                    }
                )
    named = soql(ACRIS["parties"], _like_all("name", ws) + " AND party_type='1'", get, 2000)
    ids = sorted(
        {r["document_id"] for r in named if set(key.split()) <= set(words(r.get("name")).split())}
    )
    for part in _chunks(ids):
        for m in soql(ACRIS["master"], f"document_id in ({_in(part)})", get):
            if m.get("doc_type") in CLEAN_CODES:
                found.append(
                    {
                        "source": "acris",
                        "id": m["document_id"],
                        "code": m["doc_type"],
                        "recorded": (m.get("recorded_datetime") or "")[:10],
                        "release_checked": False,
                    }
                )
    boro, block, lot = bbl.split("-")
    boro_name = {"1": "MANHATTAN", "2": "BRONX", "3": "BROOKLYN", "4": "QUEENS", "5": "STATEN IS"}
    oath = soql(
        OATH,
        f"violation_location_borough='{boro_name[boro]}' AND "
        f"violation_location_block_no='{int(block):05d}' AND "
        f"violation_location_lot_no='{int(lot):04d}' AND balance_due > 0 AND "
        "date_judgment_docketed IS NOT NULL",
        get,
        200,
    )
    for o in oath:
        found.append(
            {
                "source": "oath_at_their_lot",
                "id": o.get("ticket_number"),
                "respondent": o.get("respondent_last_name"),
                "balance_due": o.get("balance_due"),
            }
        )
    return {
        "rules_version": AUDIT_RULES_VERSION,
        "name": name,
        "lot": bbl,
        "found": found,
        "clean": not found,
        "not_looked_up": [
            "bankruptcy (CourtListener budget)",
            "NY county clerk money judgments (not free online)",
        ],
    }


# Identity (audit rules, version 1).
# Same name: one debtor record (a NYS tax warrant) and one owner of a NYC lot with the same name.
#   same_address  the warrant's street address and ZIP are the lot's (PLUTO), or the address
#                 a grantee of the same name gave on a deed to the lot (ACRIS parties);
#   zip_only      the same ZIP, a different street;
#   no_link       neither; not_grantee: no deed to the lot names that name at all.
# LLC: an owner whose name is an entity's, looked up by exact name in the state's file of
# active entities (data.ny.gov n9v6-gdp6); the record names the DOS process recipient only
# (members of an LLC are not public), so "who is behind it" goes no further than that.
def pluto_lot(bbl: str, get: Getter) -> dict[str, Any]:
    boro, block, lot = bbl.split("-")
    rows = soql(
        PLUTO, f"borocode='{int(boro)}' AND block='{int(block)}' AND lot='{int(lot)}'", get, 5
    )
    return rows[0] if rows else {}


def warrant_by_uid(
    uid: str, filed_on: str, get: Getter, amount: float | None = None
) -> dict[str, Any] | None:
    """The source row of the warrant whose index uid this is: the index keeps only a hash of
    the warrant number, so the warrants filed that day are read and the one whose number
    hashes to the uid (the adapter's stable_id) is taken; an exact match or nothing."""
    from equity.schema.ids import stable_id

    where = f"warrant_filed_date = '{filed_on}T00:00:00.000'"
    if amount is not None:  # a busy day has more rows (status versions) than one page
        where += f" AND warrant_filed_amount between {amount - 0.005:.3f} and {amount + 0.005:.3f}"
    for w in soql(WARRANTS, where, get, 5000, base=NYS):
        if stable_id("ny.dtf.tax_warrants", "lien", str(w.get("warrant_id"))) == uid:
            return dict(w)
    return None


def same_name_expected(subject: Mapping[str, Any], get: Getter) -> dict[str, Any]:
    bbl, owner_name = str(subject["bbl"]), str(subject.get("owner_name"))
    amt = subject.get("amount")
    w = warrant_by_uid(str(subject["warrant_uid"]), str(subject["filed_on"]), get,
                       float(amt) if amt is not None else None)  # fmt: skip
    if w is None:
        return {"unreachable": "no warrant filed that day for that amount hashes to the index uid"}
    warrant_id = str(w.get("warrant_id"))
    lines = [street(w.get(k)) for k in ("debtor_address_1", "debtor_address_2")]
    wline = next((x for x in lines if x and x.split()[0][:1].isdigit()), "")
    wzip = (w.get("zip_code") or "")[:5]
    lot = pluto_lot(bbl, get)
    lzip, lline = str(lot.get("zipcode") or "")[:5], street(lot.get("address"))
    boro, block, lt = bbl.split("-")
    docs = nyc_documents(boro, int(block), int(lt), get)
    key = words(owner_name)
    grantee_addrs = []
    for d, m in docs["master"].items():
        if m.get("doc_type") not in DEEDS:
            continue
        for p in docs["parties"].get(d, []):
            if str(p.get("party_type")) == "2" and words(p.get("name")) == key:
                grantee_addrs.append((street(p.get("address_1")), str(p.get("zip") or "")[:5]))
    same_lot = bool(wline) and (wline, wzip) == (lline, lzip)
    same = same_lot or (bool(wline) and (wline, wzip) in grantee_addrs)
    zips = {lzip} | {z for _, z in grantee_addrs}
    basis = ("lot" if same_lot or (not same and wzip and wzip == lzip) else
             "deed_address" if same or (wzip and wzip in zips) else None)  # fmt: skip
    verdict = (
        "same_address"
        if same
        else "zip_only"
        if wzip and wzip in zips
        else "not_grantee"
        if not grantee_addrs
        else "no_link"
    )
    return {
        "rules_version": AUDIT_RULES_VERSION,
        "warrant_id": warrant_id,
        "lot": bbl,
        "verdict": verdict,
        "warrant_has_street": bool(wline),
        "deeds_naming_owner": len(grantee_addrs),
        "basis": basis,
    }


def llc_expected(name: str, get: Getter) -> dict[str, Any]:
    """Active entities whose name is this one, letters and digits compared (punctuation and
    spacing ignored, the legal form kept): read by the name's words, then filtered."""

    def alnum(x: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", x.upper())

    target = alnum(name)
    tokens = sorted(set(re.findall(r"[A-Z0-9]+", name.upper())), key=len, reverse=True)[:6]
    rows: list[dict[str, Any]] = []
    if tokens:
        where = " AND ".join(f"upper(current_entity_name) like '%{t}%'" for t in tokens)
        got = get(NYS + "n9v6-gdp6.json?" + urllib.parse.urlencode({"$where": where,
                                                                     "$limit": 5000}))  # fmt: skip
        rows = [r for r in got if alnum(str(r.get("current_entity_name"))) == target] if isinstance(
            got, list) else []  # fmt: skip
    return {"rules_version": AUDIT_RULES_VERSION, "name": name,
            "dos_ids": sorted(str(r.get("dos_id")) for r in rows),
            "names": sorted({str(r.get("current_entity_name")) for r in rows}),
            "process_names": sorted({str(r.get("dos_process_name")) for r in rows
                                     if r.get("dos_process_name")}),
            "found_active": bool(rows)}  # fmt: skip


def cites_kinds(doc_id: str, get: Getter) -> list[str]:
    """How an ACRIS document cites what it cites: doc_id, crfn and/or reel (its references)."""
    rows = get(NYC + "pwkr-dpni.json?" + urllib.parse.urlencode({"document_id": doc_id}))
    kinds = set()
    for r in rows if isinstance(rows, list) else []:
        if r.get("reference_by_doc_id"):
            kinds.add("doc_id")
        elif r.get("reference_by_crfn_"):
            kinds.add("crfn")
        elif (r.get("reference_by_reel_page") or "0") not in ("0", ""):
            kinds.add("reel")
    return sorted(kinds)


def load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text()) or {}
    data.setdefault("cases", [])
    return data


def save(path: Path, data: Mapping[str, Any]) -> None:
    path.write_text(yaml.safe_dump(dict(data), sort_keys=False, allow_unicode=True, width=100))


def derive_nyc(path: Path, get: Getter | None = None, again: bool = False) -> int:
    """Fill `expected` for every NYC case (subject.bbl = 'boro-block-lot', or a warrant_id) not
    derived yet; `again` derives every case again (from the cache where it was read)."""
    get = get or cached(http_json)
    data = load(path)
    n = 0
    for case in data["cases"]:
        subject = case.get("subject") or {}
        bbl, warrant, opa = subject.get("bbl"), subject.get("warrant_id"), subject.get("opa")
        ticket = subject.get("oath_ticket")
        person = subject.get("person")
        llc = subject.get("llc")
        if not (bbl or warrant or opa or ticket or llc or subject.get("warrant_uid")) or (
            case.get("expected") and not again
        ):
            continue
        try:
            if llc:
                exp = llc_expected(str(llc), get)
            elif subject.get("warrant_uid") and bbl:
                exp = same_name_expected(subject, get)
            elif person:
                exp = clean_expected(str(person), str(bbl), get)
            elif ticket:
                exp = oath_expected(str(ticket), get)
            elif opa:
                exp = phl_expected(str(opa), get)
            elif warrant:
                exp = nyc_warrant_expected(str(warrant), get, datetime.now(UTC).date().isoformat())
            else:
                boro, block, lot = str(bbl).split("-")
                exp = nyc_expected(nyc_documents(boro, int(block), int(lot), get))
            exp["source"] = {
                "service": "data.ny.gov active corporations"
                if llc
                else "data.ny.gov tax warrants, NYC PLUTO, ACRIS deeds"
                if subject.get("warrant_uid") and bbl
                else "data.ny.gov tax warrants, ACRIS parties and master, OATH"
                if person
                else "data.cityofnewyork.us OATH case status and ACRIS"
                if ticket
                else "phl.carto.com rtt_summary and opa_properties_public"
                if opa
                else "data.ny.gov tax warrants, NYC PLUTO and ACRIS"
                if warrant
                else "data.cityofnewyork.us ACRIS (master, parties, legals, references)",
                "read_at": datetime.now(UTC).isoformat(),
            }
        except (OSError, ValueError) as e:
            exp = {"unreachable": str(e)}
        case["expected"] = exp
        n += 1
        save(path, data)
    return n


def case_misses(res: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Every (tag, cause) of one result: `misses` when the result lists them, else its first
    miss and the causes of `other_misses` (results written before every miss was listed)."""
    if res.get("outcome") != "miss":
        return []
    if res.get("misses"):
        return [(str(m.get("tag")), str(m.get("cause"))) for m in res["misses"]]
    first = (str(res.get("tag")), str(res.get("cause") or "unstated"))
    return [first] + [(first[0], str(c)) for c in res.get("other_misses") or []]


def _blank(planned: int) -> dict[str, int]:
    return {"planned": planned, "cases": 0, **dict.fromkeys(RESULTS, 0), **dict.fromkeys(TAGS, 0)}


def accuracy(k: Mapping[str, int]) -> tuple[float | None, float | None]:
    """(right share of the cases that can be known, share that cannot be known). Unknowns
    count against the score; what cannot be known is left out of it and shown beside it."""
    known = sum(k.get(r, 0) for r in RESULTS if r != "unverifiable")
    total = known + k.get("unverifiable", 0)
    return (k.get("match", 0) / known if known else None,
            k.get("unverifiable", 0) / total if total else None)  # fmt: skip


FLOORS = Path(__file__).resolve().parents[2] / "config" / "accuracy_floors.yaml"


def below_floors(scores: Mapping[str, Any], floors: Mapping[str, Any]) -> list[str]:
    """Each kind whose accuracy (right / knowable) is under its floor, as a line naming only
    the kind and the two numbers (no case, name or address). A kind with a floor and no
    knowable case is below it too: a floor must keep being measured."""
    out = []
    for kind, floor in sorted(floors.items()):
        acc, _ = accuracy(scores["kinds"].get(kind) or {})
        if acc is None or acc + 1e-9 < float(floor):
            out.append(f"{kind}: {'none knowable' if acc is None else f'{acc:.3f}'} "
                       f"< floor {float(floor):.3f}")  # fmt: skip
    return out


def floors_fallen(now: Mapping[str, Any], before: Mapping[str, Any]) -> list[str]:
    """The floors lowered or dropped since `before` (a floor may rise, never fall)."""
    out = []
    for group, kinds in before.items():
        for kind, floor in (kinds or {}).items():
            new = (now.get(group) or {}).get(kind)
            if new is None or float(new) + 1e-9 < float(floor):
                out.append(f"{group}.{kind}: {floor} -> {new}")
    return out


def score(data: Mapping[str, Any]) -> dict[str, Any]:
    """Per kind: cases, each result, misses by the tag of their first difference; leaks ranked
    by how many cases share a kind, tag and cause, counting every difference of a case."""
    kinds: dict[str, dict[str, int]] = {k: _blank(v) for k, v in KINDS.items()}
    leaks: dict[tuple[str, str, str], int] = defaultdict(int)
    questions: list[dict[str, Any]] = []
    for c in data.get("cases", []):
        k = kinds.setdefault(c.get("kind", "?"), _blank(0))
        res = c.get("result") or {}
        k["cases"] += 1
        outcome = str(res.get("outcome") or "")
        if outcome in RESULTS:
            k[outcome] += 1
        if outcome == "miss":
            tag = str(res.get("tag")) if res.get("tag") in TAGS else "untagged"
            k[tag] = k.get(tag, 0) + 1
            for t, cause in dict.fromkeys(case_misses(res)):
                tag_i = t if t in TAGS else "untagged"
                leaks[(str(c.get("kind", "?")), tag_i, cause)] += 1
        if res.get("question"):
            questions.append(
                {"case": c.get("id"), "kind": c.get("kind"), "question": res["question"]}
            )
    ranked = [
        {"kind": k, "tag": t, "cause": cause, "misses": n}
        for (k, t, cause), n in sorted(leaks.items(), key=lambda x: (-x[1], x[0]))
    ]
    return {"kinds": kinds, "leaks": ranked, "questions": questions}


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.0f}%"


def report(paths: list[Path]) -> str:
    """Markdown: the score for each kind with the share that cannot be known beside it, the
    leaks ranked (every difference of a case), the questions. Names no one (causes only)."""
    cases = [c for p in paths for c in load(p)["cases"] if c.get("kind") in KINDS]
    sc = score({"cases": cases})
    out = [
        "| kind | planned | run | right | wrong | unknown | unknown, data held | cannot be "
        "known | missing data | wrong match | wrong rule | score (right / knowable) | "
        "cannot be known |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for k, v in sc["kinds"].items():
        acc, cannot = accuracy(v)
        out.append(
            f"| {k} | {v['planned']} | {v['cases']} | {v['match']} | {v['miss']} | "
            f"{v['unknown']} | {v['unknown_had_data']} | {v['unverifiable']} | "
            f"{v['missing_data']} | {v['wrong_match']} | {v['wrong_rule']} | {_pct(acc)} | "
            f"{_pct(cannot)} |"
        )
    out += ["", "| cases | kind | tag | cause |", "|---|---|---|---|"]
    out += [f"| {x['misses']} | {x['kind']} | {x['tag']} | {x['cause']} |" for x in sc["leaks"]]
    qs: dict[str, list[str]] = {}
    for q in sc["questions"]:
        qs.setdefault(q["question"], []).append(str(q["case"]))
    out += ["", "Questions (legal rules no one has approved):"]
    out += [f"- {q} ({len(ids)} cases)" for q, ids in qs.items()]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("derive", "score"):
        sub.add_parser(name).add_argument("cases", type=Path)
    sub.add_parser("report").add_argument("cases", type=Path, nargs="+")
    sub.choices["derive"].add_argument("--again", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "report":
        print(report(args.cases), end="")
    elif args.cmd == "derive":
        print(f"derived {derive_nyc(args.cases, again=args.again)} cases")
    else:
        print(json.dumps(score(load(args.cases)), indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
