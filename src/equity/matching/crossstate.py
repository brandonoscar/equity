"""Owners elsewhere: property a run's own owner lists do not hold.

A run reads the owner lists of its state, or of one part of it: Texas, Ohio, Illinois and eleven
other states are split into several runs. So a debtor's property was not seen when it is
  - in another state, its tax bill mailed to the debtor's home (owner_basis 'out_of_state')
  - in the same state, in a list only another run reads ('elsewhere_in_state')

The lookup is a folder with one file per state reached and owner source, so a run reads only its
own state's files, and a source is built alone in limited memory:

  <TX>/<source>.parquet     the source's owner records that reach TX, ordered by ZIP: mailed into
                            TX from a parcel in another state (a roll that prints no state, or
                            a state's name: by its ZIP; another state printed, as for Tokyo or
                            Ontario, is not a US state); for a TX source some TX run does not
                            read, also every owner of its TX lots, wherever mailed
  _built/<RUN>.json         for each source the run builds: rows by state, or why there is none.
                            Only files named here are read, so an old one is never picked up,
                            and only for sources a run still configured reads (the builder's
                            entry first: a new run that sorts first does not lose a built
                            source before its own build is stored).

Each source is built by the first run that reads it, from the tables the weekly match has just
downloaded, for the next week's runs. The first time, `build --from-storage` downloads them.

A run adds the records that can meet one of its debtors (same building; same name and ZIP; same
company in the county of the debt; each name of a joint, trust or alias name counts) to its owners,
so every rule applies to them as to any owner. A lot one of its own lists holds (the same parcel
id, or the same property street line and ZIP: two lists can hold one lot under two parcel ids) is
read there already, so it is not added again; the rest of its county is (a city roll does not
cover its county).
Without the lookup a run stops: it used to go on and find none of this property, silently.

    uv run python -m equity.matching.crossstate build --run AZ-PIMA --out DIR [--from-storage]
    uv run python -m equity.matching.crossstate pull --run AZ-PIMA --out DIR

The files name people: git-ignored, and never an artifact or a log line.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.geo import counties
from equity.lake_sync import DEFAULT_URL, Store, pull_parts

FOLDER = "_national/owners_elsewhere"
INDEX = Path("data/derived") / FOLDER
TABLES = ("address", "party", "owner_snapshot", "parcel", "parcel_assessment")
MEMORY = "4GB"
SLICE_ROWS = 1_000_000  # a source is joined this many owner rows at a time (Texas has 14 million)


def _runs_reading() -> dict[str, list[str]]:
    from equity.matching.resolve import STATES

    found: dict[str, list[str]] = {}
    for run in sorted(STATES):
        for source in STATES[run]["owners"]:
            found.setdefault(source, []).append(run)
    return found


def owner_sources() -> list[str]:
    return sorted(_runs_reading())


def built_by(run: str) -> list[str]:
    """The owner sources whose files this run builds: those no earlier run reads."""
    return sorted(s for s, runs in _runs_reading().items() if runs[0] == run)


def in_state_too(source: str) -> bool:
    """Whether some run of the source's state does not read it, and so needs its in-state owners."""
    from equity.matching.resolve import STATES, run_state

    reading = _runs_reading().get(source, [])
    states = {run_state(r) for r in reading}
    return any(run_state(r) in states and r not in reading for r in STATES)


@cache
def _states() -> list[tuple[str, str]]:
    return sorted({(c.state, c.state_fips) for c in counties()})


# The state of a ZIP code's first three digits (USPS), for rolls that print a ZIP and no state.
# Prefixes that belong to two states, or to the military, are left out.
ZIP_STATES = (
    "AL 350-369, AK 995-999, AZ 850-865, AR 716-729, CA 900-961, CO 800-816, CT 060-069, "
    "DC 200 202-205, DE 197-199, FL 320-339 341-342 344 346-347 349, GA 300-319 398-399, "
    "HI 967-968, IA 500-528, ID 832-838, IL 600-629, IN 460-479, KS 660-679, KY 400-427, "
    "LA 700-714, MA 010-027 055, MD 206-219, ME 039-049, MI 480-499, MN 550-567, MO 630-658, "
    "MS 386-397, MT 590-599, NC 270-289, ND 580-588, NE 680-693, NH 030-038, NJ 070-089, "
    "NM 870-884, NV 889-898, NY 005 100-149, OH 430-459, OK 730-732 734-749, OR 970-979, "
    "PA 150-196, RI 028-029, SC 290-299, SD 570-577, TN 370-385, TX 733 750-799 885, "
    "UT 840-847, VA 201 220-246, VT 050-054 056-059, WA 980-994, WI 530-549, WV 247-268, "
    "WY 820-831"
)


# Spelled-out names and the old (pre-USPS) abbreviations some rolls print in place of the code:
# their ZIP says the state, as for none. Compared by letters only ("N.Y." is NY, "W. VA." WVA).
STATE_NAMES = (
    "ALABAMA, ALASKA, ARIZONA, ARKANSAS, CALIFORNIA, COLORADO, CONNECTICUT, DELAWARE, "
    "DISTRICT OF COLUMBIA, FLORIDA, GEORGIA, HAWAII, IDAHO, ILLINOIS, INDIANA, IOWA, KANSAS, "
    "KENTUCKY, LOUISIANA, MAINE, MARYLAND, MASSACHUSETTS, MICHIGAN, MINNESOTA, MISSISSIPPI, "
    "MISSOURI, MONTANA, NEBRASKA, NEVADA, NEW HAMPSHIRE, NEW JERSEY, NEW MEXICO, NEW YORK, "
    "NORTH CAROLINA, NORTH DAKOTA, OHIO, OKLAHOMA, OREGON, PENNSYLVANIA, RHODE ISLAND, "
    "SOUTH CAROLINA, SOUTH DAKOTA, TENNESSEE, TEXAS, UTAH, VERMONT, VIRGINIA, WASHINGTON, "
    "WEST VIRGINIA, WISCONSIN, WYOMING, "
    "ALA, ARIZ, ARK, CAL, CALIF, COLO, CONN, DEL, FLA, ILL, IND, KAN, KANS, MASS, MICH, MINN, "
    "MISS, MONT, NEB, NEBR, NEV, N MEX, N DAK, S DAK, OKLA, ORE, OREG, PENN, PENNA, TENN, TEX, "
    "WASH, W VA, WIS, WISC, WYO"
)


def zip_states() -> dict[str, str]:
    """{first three digits of a ZIP: state}."""
    found: dict[str, str] = {}
    for part in ZIP_STATES.split(", "):
        state, *ranges = part.split()
        for r in ranges:
            first, _, last = r.partition("-")
            found |= {f"{n:03d}": state for n in range(int(first), int(last or first) + 1)}
    return found


ROWS_SQL = """
WITH worth AS (  -- the run's own rule (resolve.py parcel_value): latest year with a value,
    -- an appraisal before an assessment, above 0 before 0, then the lower of two
    SELECT parcel_uid, coalesce(appraised_total, assessed_value) AS value
    FROM x_assess
    WHERE hash(parcel_uid) % $slices = $slice
      AND coalesce(appraised_total, assessed_value) IS NOT NULL
    QUALIFY row_number() OVER (PARTITION BY parcel_uid ORDER BY tax_year DESC NULLS LAST,
                               appraised_total IS NULL,
                               coalesce(appraised_total, assessed_value) <= 0,
                               coalesce(appraised_total, assessed_value)) = 1
), snap AS (
    SELECT DISTINCT parcel_uid, party_id FROM x_snap WHERE hash(parcel_uid) % $slices = $slice
), r AS (
    SELECT DISTINCT p.party_id, p.raw_name, p.party_kind, p.org_name_norm, s.parcel_uid,
           st.abbr AS parcel_state, m.line1, m.city, m.zip5,
           sa.line1 AS situs_line1, sa.city AS situs_city, sa.zip5 AS situs_zip5,
           -- No state printed, or a state's name: the ZIP's. Anything else printed (TO for
           -- Tokyo, ON for Ontario) is abroad, whatever its postal code looks like.
           coalesce(ms.abbr, CASE WHEN letters(m.state) = '' OR sn.name IS NOT NULL
                                  THEN z.state END) AS mail_state
    FROM snap s JOIN x_party p USING (party_id)
    JOIN x_state st ON st.fips = left(s.parcel_uid, 2)
    LEFT JOIN x_addr m ON m.address_id = p.address_id
    LEFT JOIN x_state ms ON ms.abbr = letters(m.state)
    LEFT JOIN x_state_name sn ON sn.name = letters(m.state)
    LEFT JOIN x_zip z ON z.zip3 = left(m.zip5, 3)
    LEFT JOIN x_parcel pc ON pc.parcel_uid = s.parcel_uid
    LEFT JOIN x_addr sa ON sa.address_id = pc.situs_address_id
    WHERE trim(coalesce(p.raw_name, '')) <> ''
)
SELECT r.* EXCLUDE (mail_state), w.value, unnest(CASE
    WHEN coalesce(r.mail_state, r.parcel_state) = r.parcel_state THEN [r.parcel_state]
    -- mailed out of state: also the lot's own state, for its runs that do not read the list
    WHEN $in_state THEN [r.mail_state, r.parcel_state]
    ELSE [r.mail_state] END) AS reaches
FROM r LEFT JOIN worth w USING (parcel_uid)
WHERE coalesce(r.mail_state, r.parcel_state) <> r.parcel_state OR $in_state
"""


def build_source(
    lake: Path, source: str, out: Path, in_state: bool | None = None
) -> dict[str, int]:
    """Write one source's files under `out`; returns its rows by state reached."""
    from equity.matching.resolve import _view

    with tempfile.TemporaryDirectory(dir=out) as spill, duckdb.connect() as con:
        con.execute(f"SET temp_directory = '{spill}'")
        con.execute(f"SET memory_limit = '{MEMORY}'")
        con.execute("SET preserve_insertion_order = false")
        for name, table in (("x_party", "party"), ("x_addr", "address"),
                            ("x_snap", "owner_snapshot"), ("x_parcel", "parcel"),
                            ("x_assess", "parcel_assessment")):  # fmt: skip
            _view(con, name, lake, [source], table)
        con.execute("CREATE TEMP TABLE x_state (abbr VARCHAR, fips VARCHAR)")
        con.executemany("INSERT INTO x_state VALUES (?, ?)", _states())
        con.execute("CREATE TEMP TABLE x_zip (zip3 VARCHAR, state VARCHAR)")
        con.executemany("INSERT INTO x_zip VALUES (?, ?)", sorted(zip_states().items()))
        con.execute("CREATE TEMP MACRO letters(s) AS"
                    " regexp_replace(upper(coalesce(s, '')), '[^A-Z]', '', 'g')")  # fmt: skip
        con.execute("CREATE TEMP TABLE x_state_name (name VARCHAR)")
        names = [[n] for n in STATE_NAMES.split(", ")]
        con.executemany("INSERT INTO x_state_name VALUES (letters(?))", names)
        total = con.execute("SELECT count(*) FROM x_snap").fetchone()
        slices = 1 + (total[0] if total else 0) // SLICE_ROWS
        in_state = in_state_too(source) if in_state is None else in_state
        for n in range(slices):
            into = "INSERT INTO xs_rows" if n else "CREATE TEMP TABLE xs_rows AS"
            con.execute(f"{into} {ROWS_SQL}",
                        {"in_state": in_state, "slices": slices, "slice": n})  # fmt: skip
        rows = {str(st): int(n) for st, n in con.execute(
            "SELECT reaches, count(*) FROM xs_rows GROUP BY 1 ORDER BY 1").fetchall()}  # fmt: skip
        for state in rows:
            path = out / state / f"{source}.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            con.execute(
                "COPY (SELECT * EXCLUDE (reaches) FROM xs_rows"  # noqa: S608 - state codes
                f" WHERE reaches = '{state}' ORDER BY zip5, party_id, parcel_uid)"
                f" TO '{path.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"
            )
    return rows


def build(
    lake: Path, out: Path, run: str, sources: list[str] | None = None, store: Store | None = None,
    before: Path | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Build the files of the sources `run` is the builder of, one source at a time, and write its
    manifest last. With a store, each source is downloaded first and deleted after. A source that
    is not whole keeps the entry (and stored files) it has in `before`, last week's lookup, and
    "built": true when that was a whole build with no rows to store (so not one never built)."""
    from equity.matching.run_gate import absent

    out.mkdir(parents=True, exist_ok=True)
    old = entries(before) if before and any((before / "_built").glob("*.json")) else {}
    done: dict[str, Any] = {}
    for source in built_by(run) if sources is None else sources:
        if store is not None:
            pull_parts(store, lake, [source], list(TABLES))
        why = absent(lake, [source], TABLES).get(source)
        if why is None:
            done[source] = {"rows": build_source(lake, source, out)}
        else:
            was = old.get(source, {"rows": {}})
            done[source] = {**was, "not_built": why}
            if source in old and "not_built" not in was and not was["rows"]:
                done[source]["built"] = True
        if store is not None:
            shutil.rmtree(lake / source, ignore_errors=True)
    path = out / "_built" / f"{run}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(done, indent=1))
    return done


def entries(folder: Path) -> dict[str, Any]:
    """{source: its manifest entry} of a lookup. Raises when there is no lookup. An entry counts
    only while the manifest's run is still configured and still reads its source (a run renamed,
    split or taken out leaves its old manifest behind). Of several, the earliest reading run's:
    the builder's, or, until a new builder's manifest is stored, the one that built it before."""
    found: dict[str, Any] = {}
    rank: dict[str, int] = {}
    paths = sorted((folder / "_built").glob("*.json"))
    reading = _runs_reading()
    for path in paths:
        for s, e in json.loads(path.read_text()).items():
            runs = reading.get(s, [])
            if path.stem in runs and runs.index(path.stem) < rank.get(s, len(runs)):
                found[s], rank[s] = e, runs.index(path.stem)
    if not paths:
        raise FileNotFoundError(
            f"no owner lookup in {folder}: property in other counties and states would be missed. "
            "Build it (equity.matching.crossstate build) or fetch it (pull)."
        )
    return found


def files(folder: Path, state: str, own: list[str]) -> list[Path]:
    """The lookup's files for a run of `state` that reads the owner lists `own` itself. Raises
    when one the manifests name is not there."""
    wanted = [folder / state / f"{s}.parquet" for s, e in sorted(entries(folder).items())
              if e["rows"].get(state) and s not in own]  # fmt: skip
    lost = [p.name for p in wanted if not p.exists()]
    if lost:
        raise FileNotFoundError(f"the owner lookup lacks {len(lost)} files of {state}: {lost[:5]}")
    return wanted


def pull(store: Store, run: str, out: Path) -> int:
    """Download the manifests and the files this run reads; returns how many files. A file an
    earlier run on this machine fetched (same size) is not downloaded again."""
    from equity.matching.resolve import STATES, run_state

    prefix = f"derived/{FOLDER}"
    built = out / "_built"
    built.mkdir(parents=True, exist_ok=True)
    for name in store.list_dir(f"{prefix}/_built/")[0]:
        (built / name).write_bytes(store.download(f"{prefix}/_built/{name}"))
    state, own = run_state(run), STATES[run]["owners"]
    names = [f"{s}.parquet" for s, e in sorted(entries(out).items())
             if e["rows"].get(state) and s not in own]  # fmt: skip
    (out / state).mkdir(exist_ok=True)
    sizes = store.list_dir(f"{prefix}/{state}/")[0] if names else {}
    for name in names:
        path = out / state / name
        if not (path.exists() and path.stat().st_size == sizes.get(name)):
            path.write_bytes(store.download(f"{prefix}/{state}/{name}"))
    return len(names)


# Owner rows for a run: the lookup's records that can meet one of its debtors, keyed like owners.
KEEP_SQL = """
CREATE TEMP TABLE xs_keys AS
SELECT *, street_norm(line1) || '|' || zip5 AS mail_key,
       street_norm(situs_line1) || '|' || situs_zip5 AS situs_key,
       street_norm(unit_strip(line1)) || '|' || zip5 AS mail_base,
       street_norm(unit_strip(situs_line1)) || '|' || situs_zip5 AS situs_base,
       name_key(raw_name) AS name_key
FROM read_parquet($files);
"""
LOAD_SQL = """
CREATE TEMP TABLE xs_debtor AS
WITH named AS (  -- each debtor under its own name, and each name of a joint, trust or alias name
    SELECT party_kind, name_key, org_name_norm, zip5, county FROM debtors
    UNION ALL
    SELECT v.party_kind, name_key(v.variant), v.org_name_norm, d.zip5, d.county
    FROM debtors d JOIN xs_debtor_variant v ON v.raw_name = d.raw_name
)
SELECT DISTINCT addr_key AS k FROM debtors WHERE addr_key IS NOT NULL
UNION
SELECT DISTINCT a.base_key FROM debtors d JOIN addr a ON a.addr_key = d.addr_key
WHERE a.base_key IS NOT NULL
UNION
SELECT DISTINCT 'person:' || name_key || '|' || zip5 FROM named
WHERE party_kind <> 'org' AND zip5 IS NOT NULL AND name_words(name_key) >= 2
UNION
SELECT DISTINCT 'org:' || org_name_norm || '|' || p FROM (
    SELECT org_name_norm, unnest([zip5, county]) AS p FROM named
    WHERE party_kind = 'org' AND org_name_norm <> '')
WHERE p IS NOT NULL;
-- Lots the run's own lists hold, read there already, maybe under another parcel id (the same
-- property street line and ZIP). The rest of their county is not read there (a city roll).
CREATE TEMP TABLE xs_own_lot AS
SELECT DISTINCT parcel_uid FROM o_parcel WHERE parcel_uid IS NOT NULL
UNION SELECT DISTINCT parcel_uid FROM owners WHERE parcel_uid IS NOT NULL;
CREATE TEMP TABLE xs_own_situs AS
SELECT DISTINCT situs_key FROM owners WHERE situs_key IS NOT NULL;
CREATE TEMP TABLE xs_rows AS
SELECT DISTINCT x.* EXCLUDE (k_name, k_org),
       'xs:' || md5(concat_ws('|', line1, city, zip5)) AS mail_id,
       'xs:' || md5(concat_ws('|', situs_line1, situs_city, situs_zip5)) AS situs_id
FROM (SELECT *, name_key AS k_name, org_name_norm AS k_org FROM xs_keys
      UNION ALL  -- and under each name of a joint, trust or alias owner name
      SELECT x.*, name_key(v.variant), v.org_name_norm
      FROM xs_keys x JOIN xs_owner_variant v ON v.raw_name = x.raw_name) x
WHERE parcel_uid NOT IN (SELECT parcel_uid FROM xs_own_lot)
  AND (situs_key IS NULL OR situs_key NOT IN (SELECT situs_key FROM xs_own_situs))
  AND (mail_key IN (SELECT k FROM xs_debtor) OR situs_key IN (SELECT k FROM xs_debtor)
   OR mail_base IN (SELECT k FROM xs_debtor) OR situs_base IN (SELECT k FROM xs_debtor)
   OR 'person:' || k_name || '|' || zip5 IN (SELECT k FROM xs_debtor)
   OR 'person:' || k_name || '|' || situs_zip5 IN (SELECT k FROM xs_debtor)
   OR 'org:' || k_org || '|' || zip5 IN (SELECT k FROM xs_debtor)
   OR 'org:' || k_org || '|' || situs_zip5 IN (SELECT k FROM xs_debtor)
   OR 'org:' || k_org || '|' || left(parcel_uid, 5) IN (SELECT k FROM xs_debtor));
INSERT INTO addr
SELECT DISTINCT id,
       CASE WHEN street_norm(line1) <> '' AND zip5 IS NOT NULL
            THEN street_norm(line1) || '|' || zip5 END,
       CASE WHEN street_norm(line1) <> '' AND city IS NOT NULL
            THEN street_norm(line1) || '|' || upper(trim(city)) END,
       zip5,
       CASE WHEN len(string_split(street_norm(unit_strip(line1)), ' ')) >= 2
                 AND zip5 IS NOT NULL
            THEN street_norm(unit_strip(line1)) || '|' || zip5 END
FROM (SELECT mail_id AS id, line1, city, zip5 FROM xs_rows
      UNION SELECT situs_id, situs_line1, situs_city, situs_zip5 FROM xs_rows);
INSERT INTO owners
SELECT DISTINCT x.party_id, x.raw_name, x.party_kind, x.org_name_norm, x.parcel_uid,
       x.name_key, suffix_key(x.raw_name), m.addr_key, m.zip5, s.addr_key, s.zip5,
       m.town_key, s.town_key,
       CASE WHEN x.parcel_state = $state THEN 'elsewhere_in_state' ELSE 'out_of_state' END,
       NULL::DATE, NULL
FROM xs_rows x JOIN addr m ON m.address_id = x.mail_id JOIN addr s ON s.address_id = x.situs_id
WHERE NOT EXISTS (SELECT 1 FROM owners o
                  WHERE o.party_id = x.party_id AND o.parcel_uid = x.parcel_uid);
CREATE TEMP TABLE xs_value AS
SELECT parcel_uid, max(value) AS value FROM xs_rows WHERE value IS NOT NULL GROUP BY 1;
"""


def load(con: duckdb.DuckDBPyConnection, folder: Path, state: str, own: list[str]) -> None:
    """Add the lookup's records that reach `state` and can meet a debtor to the run's owners.
    Call it when every debtor is in. Leaves their parcels' values in xs_value."""
    from equity.matching.resolve import name_variant_table

    found = files(folder, state, own)
    con.execute("DROP TABLE IF EXISTS xs_value")
    if not found:
        con.execute("CREATE TEMP TABLE xs_value (parcel_uid VARCHAR, value DOUBLE)")
        return
    con.execute(KEEP_SQL, {"files": [p.as_posix() for p in found]})
    name_variant_table(con, "xs_debtor_variant", "SELECT raw_name FROM debtors")
    name_variant_table(con, "xs_owner_variant", "SELECT raw_name FROM xs_keys")
    for statement in LOAD_SQL.split(";\n"):
        if statement.strip():
            con.execute(statement, {"state": state} if "$state" in statement else None)
    for table in ("xs_keys", "xs_debtor", "xs_rows", "xs_own_lot", "xs_own_situs",
                  "xs_debtor_variant", "xs_owner_variant"):  # fmt: skip
        con.execute(f"DROP TABLE {table}")


def coverage(folder: Path) -> dict[str, Any]:
    """What the lookup holds, for the run's summary: sources built, sources with no whole load,
    and owner sources never in it (the gate holds a run on those): no run has built them yet, or
    every build so far found them not whole, so no row of theirs was ever stored. One once built
    whole with no row to store ("built") is in it."""
    found = entries(folder)
    never = {s for s, e in found.items()
             if "not_built" in e and not e["rows"] and not e.get("built")}  # fmt: skip
    return {
        "sources": len(found),
        "not_built": sorted(s for s, e in found.items() if "not_built" in e),
        "never_built": sorted((set(owner_sources()) - set(found)) | never),
    }


def main(argv: list[str] | None = None) -> int:
    from equity.matching.resolve import LAKE, STATES

    ap = argparse.ArgumentParser(prog="equity.matching.crossstate")
    ap.add_argument("cmd", choices=("build", "pull"))
    ap.add_argument("--run", required=True, choices=sorted(STATES))
    ap.add_argument("--out", type=Path, default=INDEX)
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--before", type=Path, help="build: last week's lookup, for sources gone since")
    ap.add_argument("--from-storage", action="store_true",
                    help="build: download each source, then delete it (empty --lake)")  # fmt: skip
    args = ap.parse_args(argv)

    def store() -> Store:
        return Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                     key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip

    if args.cmd == "pull":
        try:
            n = pull(store(), args.run, args.out)
        except FileNotFoundError as e:
            print(e, file=sys.stderr)
            return 1
        print(f"{args.run}: {n} files of the owner lookup")
        return 0
    if args.from_storage and args.lake.exists() and any(args.lake.iterdir()):
        ap.error("--from-storage deletes what it reads: give an empty --lake")
    done = build(args.lake, args.out, args.run, store=store() if args.from_storage else None,
                 before=args.before)  # fmt: skip
    rows = sum(sum(e["rows"].values()) for e in done.values() if "not_built" not in e)
    print(f"{args.run}: {rows} owner records from {len(done)} sources")
    for source, entry in done.items():
        if "not_built" in entry:
            print(f"  not built: {source}: {entry['not_built']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
