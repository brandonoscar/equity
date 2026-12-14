"""Lead export and contact log for a match run. Exact rules, no AI.

    uv run python -m equity.lead_export export --run NY [--min-amount 30000] [--county 36061]
        [--search commercial_judgments] [--registry ny.dos.corporations] [--out leads.csv]
    uv run python -m equity.lead_export log add --claim <claim_uid> --channel phone \
        --note "left a message with the holder's counsel"
    uv run python -m equity.lead_export log list [--claim <claim_uid>]

`export` writes one CSV row per unpaid claim of record in the run (claims.parquet: is_claim
and not released), largest first, with every column the run holds about it:

  claim          claim_uid, kind, source, debt kind, legal form, amount, date
  holder         the creditor of record as written, the registry entities it names and their
                 status as printed (fact holder_registry_status), and with --registry the
                 entities' principal address from those registry sources
  attorney       the attorney of record where the court source names one
  debtors        the people the claim names (people.parquet), their ids and debtor parties
  reasons        every derived fact (docs/definitions.md) on the claim, its debtor parties or
                 people, by name; yes/no facts only when yes
  assets         auto-matched parcels, their counties, and from debtor_summary the parcel
                 value and, where the run reads recorder sources, the gross equity estimate
  contacts       entries in the contact log for the claim, and the last one's date

Filters: --min-amount, --county (a matched parcel in that county FIPS), --search (only
claims a saved search's output lists, by claim_uid or judgment_uid; run equity.rules.searches
first). No rank: ordering by flag count waits on the owner's list of which flags count.

`log` keeps a private, append-only contact log (data/derived/contact_log.jsonl, git-ignored:
it names people): one JSON line per contact with the UTC time, claim, channel and note.
Lines are never edited or removed by this tool.

Output names people: it goes under data/derived/ (git-ignored) and nowhere else.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import duckdb

from equity.matching.resolve import DERIVED, LAKE, _view

CONTACT_LOG = DERIVED / "contact_log.jsonl"
BIZ_COLS = {"sos_id": "VARCHAR", "principal_address_id": "VARCHAR"}
ADDR_COLS = {"address_id": "VARCHAR", "line1": "VARCHAR", "city": "VARCHAR",
             "state": "VARCHAR", "zip5": "VARCHAR"}  # fmt: skip
# Optional run tables and the empty shape each takes when a run lacks it.
OPTIONAL = {
    "matches": "SELECT NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS parcel_uid, "
               "NULL::VARCHAR AS decision WHERE false",
    "derived_fact": "SELECT NULL::VARCHAR AS subject_id, NULL::VARCHAR AS fact, "
                    "NULL::BOOLEAN AS value_bool, NULL::VARCHAR AS related_id, "
                    "NULL::VARCHAR AS value_text WHERE false",
    "people": "SELECT NULL::VARCHAR AS person_id, NULL::VARCHAR AS name WHERE false",
    "debtor_summary": "SELECT NULL::VARCHAR AS debtor_party_id, NULL::DOUBLE AS parcel_value, "
                      "NULL::DOUBLE AS equity_est WHERE false",
}  # fmt: skip

EXPORT_SQL = """
WITH c AS (
    SELECT * FROM claims
    WHERE is_claim AND NOT released AND coalesce(amount, 0) >= $min_amount {only}
), lots AS (
    SELECT instrument_uid AS claim_uid, list(DISTINCT parcel_uid ORDER BY parcel_uid) AS parcels,
           list(DISTINCT left(parcel_uid, 5) ORDER BY left(parcel_uid, 5)) AS counties
    FROM matches WHERE decision = 'auto' AND parcel_uid IS NOT NULL
    GROUP BY instrument_uid
), holder AS (
    SELECT subject_id AS claim_uid,
           string_agg(DISTINCT related_id, '; ' ORDER BY related_id) AS holder_sos_ids,
           string_agg(DISTINCT related_id || ' ' || value_text, '; ') AS holder_registry_status
    FROM derived_fact WHERE fact = 'holder_registry_status' GROUP BY subject_id
), haddr AS (
    SELECT f.subject_id AS claim_uid,
           string_agg(DISTINCT concat_ws(', ', a.line1, a.city, a.state, a.zip5), '; ')
               AS holder_registry_address
    FROM derived_fact f JOIN h_biz b ON b.sos_id = f.related_id
    JOIN h_addr a ON a.address_id = b.principal_address_id
    WHERE f.fact = 'holder_registry_status' GROUP BY f.subject_id
), who AS (
    SELECT x.claim_uid, string_agg(DISTINCT p.name, '; ' ORDER BY p.name) AS debtor_names
    FROM (SELECT claim_uid, unnest(person_ids) AS person_id FROM c) x
    JOIN people p ON p.person_id = x.person_id GROUP BY x.claim_uid
), subj AS (
    SELECT claim_uid, claim_uid AS sid FROM c
    UNION SELECT claim_uid, unnest(debtor_party_ids) FROM c
    UNION SELECT claim_uid, unnest(person_ids) FROM c
), reasons AS (
    SELECT s.claim_uid, string_agg(DISTINCT f.fact, '; ' ORDER BY f.fact) AS reasons
    FROM subj s JOIN derived_fact f ON f.subject_id = s.sid
    WHERE coalesce(f.value_bool, true) GROUP BY s.claim_uid
), val AS (
    SELECT x.claim_uid, max(d.parcel_value) AS parcel_value, max(d.equity_est) AS equity_est
    FROM (SELECT claim_uid, unnest(debtor_party_ids) AS party_id FROM c) x
    JOIN debtor_summary d ON d.debtor_party_id = x.party_id GROUP BY x.claim_uid
), log AS (
    SELECT claim_uid, count(*) AS contacts, max(contacted_at)::DATE AS last_contact_on
    FROM contact_log GROUP BY claim_uid
)
SELECT c.claim_uid, c.claim_kind, c.source_id, c.debt_kind, c.legal_form,
       CAST(c.amount AS DOUBLE) AS amount, c.claim_on,
       array_to_string(c.creditor_names, '; ') AS holder_names, h.holder_sos_ids,
       h.holder_registry_status, ha.holder_registry_address,
       array_to_string(c.attorney_names, '; ') AS attorney_names,
       w.debtor_names, array_to_string(c.person_ids, '; ') AS person_ids,
       array_to_string(c.debtor_party_ids, '; ') AS debtor_party_ids, r.reasons,
       len(coalesce(l.parcels, [])) AS parcels_matched,
       array_to_string(l.parcels, '; ') AS parcels, array_to_string(l.counties, '; ') AS counties,
       v.parcel_value, v.equity_est, coalesce(g.contacts, 0) AS contacts, g.last_contact_on
FROM c LEFT JOIN lots l USING (claim_uid) LEFT JOIN holder h USING (claim_uid)
LEFT JOIN haddr ha USING (claim_uid) LEFT JOIN who w USING (claim_uid)
LEFT JOIN reasons r USING (claim_uid) LEFT JOIN val v USING (claim_uid)
LEFT JOIN log g USING (claim_uid)
WHERE $county IS NULL OR list_contains(coalesce(l.counties, []), $county)
ORDER BY c.amount DESC NULLS LAST, c.claim_on NULLS LAST, c.claim_uid
"""


def _table(con: duckdb.DuckDBPyConnection, name: str, path: Path) -> None:
    src = path.as_posix().replace("'", "''")
    con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{src}')")  # noqa: S608


def read_log(path: Path = CONTACT_LOG) -> list[dict[str, Any]]:
    """Every contact log line, oldest first."""
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def add_contact(claim_uid: str, channel: str, note: str, path: Path = CONTACT_LOG,
                now: dt.datetime | None = None) -> dict[str, Any]:  # fmt: skip
    """Append one contact to the log (never rewrites earlier lines)."""
    if not claim_uid or not channel:
        raise ValueError("a contact needs a claim and a channel")
    row = {"at": (now or dt.datetime.now(dt.UTC)).isoformat(timespec="seconds"),
           "claim_uid": claim_uid, "channel": channel, "note": note}  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def export(run: str, out: Path, *, derived: Path = DERIVED, lake: Path = LAKE,
           min_amount: float = 0.0, county: str | None = None, search: str | None = None,
           registry: list[str] | None = None, log: Path = CONTACT_LOG) -> int:  # fmt: skip
    """Write the run's unpaid claims to `out` as CSV; returns the row count."""
    folder = derived / run.lower()
    if not (folder / "claims.parquet").exists():
        raise FileNotFoundError(f"no claims.parquet in {folder} (run the match first)")
    con = duckdb.connect()
    _table(con, "claims", folder / "claims.parquet")
    for name, empty in OPTIONAL.items():
        path = folder / f"{name}.parquet"
        if path.exists():
            _table(con, name, path)
        else:
            con.execute(f"CREATE VIEW {name} AS {empty}")
    if "equity_est" not in {r[0] for r in con.execute("DESCRIBE debtor_summary").fetchall()}:
        con.execute("CREATE OR REPLACE VIEW debtor_summary_v AS "
                    "SELECT *, NULL::DOUBLE AS equity_est FROM debtor_summary")  # fmt: skip
        sql_summary = "debtor_summary_v"
    else:
        sql_summary = "debtor_summary"
    _view(con, "h_biz", lake, registry or [], "business", BIZ_COLS)
    _view(con, "h_addr", lake, registry or [], "address", ADDR_COLS)
    con.execute("CREATE TEMP TABLE contact_log (contacted_at TIMESTAMP, claim_uid VARCHAR)")
    rows = [(r["at"], r["claim_uid"]) for r in read_log(log)]
    if rows:
        con.executemany("INSERT INTO contact_log VALUES (?, ?)", rows)
    only = ""
    if search:
        path = folder / "searches" / f"{search}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"no output for search {search} in {folder / 'searches'}")
        _table(con, "only_rows", path)
        have = {r[0] for r in con.execute("DESCRIBE only_rows").fetchall()}
        key = next((k for k in ("claim_uid", "judgment_uid") if k in have), None)
        if key is None:
            raise ValueError(f"search {search} lists no claim_uid or judgment_uid")
        only = f"AND claim_uid IN (SELECT {key} FROM only_rows)"  # noqa: S608
    # Every piece is this module's own text or a column name checked above.
    sql = EXPORT_SQL.format(only=only).replace("JOIN debtor_summary d", f"JOIN {sql_summary} d")
    cur = con.execute(sql, {"min_amount": min_amount, "county": county})
    cols = [d[0] for d in cur.description]
    data = cur.fetchall()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(data)
    return len(data)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.lead_export")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export", help="unpaid claims of a run as CSV")
    ex.add_argument("--run", required=True, help="a match run, e.g. NY")
    ex.add_argument("--min-amount", type=float, default=0.0)
    ex.add_argument("--county", help="5-digit county FIPS of a matched parcel")
    ex.add_argument("--search", help="only claims this saved search's output lists")
    ex.add_argument("--registry", action="append", help="registry source for holder addresses")
    ex.add_argument("--out", type=Path, help="CSV path (default under data/derived/<run>/)")
    ex.add_argument("--derived", type=Path, default=DERIVED)
    ex.add_argument("--lake", type=Path, default=LAKE)
    lg = sub.add_parser("log", help="the private contact log")
    lsub = lg.add_subparsers(dest="log_cmd", required=True)
    add = lsub.add_parser("add")
    add.add_argument("--claim", required=True)
    add.add_argument("--channel", required=True, help="phone, mail, email, visit ...")
    add.add_argument("--note", default="")
    ls = lsub.add_parser("list")
    ls.add_argument("--claim")
    args = ap.parse_args(argv)
    if args.cmd == "log":
        if args.log_cmd == "add":
            print(json.dumps(add_contact(args.claim, args.channel, args.note)))
        else:
            for r in read_log():
                if args.claim is None or r["claim_uid"] == args.claim:
                    print(json.dumps(r))
        return 0
    today = dt.datetime.now(dt.UTC).date().isoformat()
    out = args.out or args.derived / args.run.lower() / "exports" / f"leads_{today}.csv"
    try:
        n = export(args.run, out, derived=args.derived, lake=args.lake,
                   min_amount=args.min_amount, county=args.county, search=args.search,
                   registry=args.registry)  # fmt: skip
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print(json.dumps({"run": args.run.upper(), "rows": n, "out": out.as_posix()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
