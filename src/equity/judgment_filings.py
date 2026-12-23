"""Judgments recorded in a county's land records, by county: judgment_lien_filing rows (V0025)
for the recorded judgment instruments of the county recorder and clerk indexes listed in
config/judgment_filings.yaml.

    uv run python -m equity.judgment_filings counts                  # filings by county, kind
    uv run python -m equity.judgment_filings backfill                # write them into the lake
    uv run python -m equity.judgment_filings backfill --source fl.putnam.or

Rule judgment_filings.recorded_judgment, version 3:
  * An instrument row of a listed source whose doc_type_raw is listed (compared upper-cased
    with runs of whitespace as one space; then with trailing digits removed) is one filing:
    county_fips = the row's jurisdiction (5 digits; any other jurisdiction gives no row),
    venue land_records, filing_kind = the listed kind, filed_on = recorded_on (no date: no
    row), instrument_uid = the instrument_uid, index_reference = '<book_type> <book>/<page>'
    and/or 'instrument <number>' as indexed.
  * A kind that records a judgment (docketed, certified_copy, abstract, ...): judgment_uid =
    the instrument_uid (the recorded document is the judgment as the land records know it).
  * A kind that acts on an earlier judgment (renewal, revival, assignment; CITED_BY): the
    row is written only for the judgment the document cites, by an instrument_ref of the
    same source with the kind's ref_type (renewal, revival: extends; assignment: assigns),
    judgment_uid = that ref's to_uid, one row per cited record. No citation: no row (the
    document is not tied to a judgment by its name or anything else).
  * judgment_class (V0061) is what the index entry prints the judgment to be, by the first
    rule of config/judgment_classes.yaml (chosen by the source_id's prefix) that matches its
    document type or its index text; no rule matches: unclear. A source no rule set covers:
    NULL. An entry of a family-court case (data minimization), or one whose text says it is a
    release, gives no row (class: drop).
  * Provenance columns are the instrument row's: the filing is the same record, restated.
  * Nothing is inferred: no link to a court case, no lien claimed, satisfactions and
    releases not listed (no index here cites the judgment they end in a way this reads).

New fetches get these rows from equity.ingest.load_fetched. `backfill` writes them for the
instrument rows already in the lake: for each listed source, each
data/lake/<source>/instrument/<part>.parquet gives data/lake/<source>/judgment_lien_filing/
<part>.parquet (rewritten each run; a part with no filing gets no file).
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load
from equity.schema.enums import VOCABULARIES

CONFIG = "judgment_filings.yaml"
CLASSES = "judgment_classes.yaml"
LAKE = Path("data/lake")
RULE_ID = "judgment_filings.recorded_judgment"
RULE_VERSION = "3"
# Kinds that act on an earlier judgment: the instrument_ref type that ties the document to it.
CITED_BY = {"renewal": "extends", "revival": "extends", "assignment": "assigns"}
REF_COLS = ("from_uid", "to_uid", "ref_type")
PROVENANCE = ("source_record_id", "source_id", "jurisdiction", "record_key", "source_uri",
              "retrieved_at", "content_sha256")  # fmt: skip
INSTRUMENT_COLS = ("instrument_uid", "instrument_number", "book_type", "book", "page",
                   "doc_type_raw", "recorded_on", "legal_desc_raw", *PROVENANCE)  # fmt: skip
UNCLEAR = "unclear"  # the entry does not say which kind of judgment it is
DROP = "drop"  # a rule's outcome: the entry is no filing here (family court, releases)
_FIPS = re.compile(r"\d{5}")
_DIGITS = re.compile(r"\d+$")


def norm(raw: str) -> str:
    return " ".join(raw.upper().split())


def parse(data: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """{source_id: {normalized doc_type_raw: filing_kind}}; raises on an unknown kind."""
    kinds = VOCABULARIES[("judgment_lien_filing", "filing_kind")]
    sources = data.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise ValueError(f"{CONFIG}: sources must be a non-empty mapping")
    out: dict[str, dict[str, str]] = {}
    for source_id, codes in sources.items():
        if not isinstance(codes, dict) or not codes:
            raise ValueError(f"{CONFIG}: {source_id} must map doc_type_raw to a filing_kind")
        mapped: dict[str, str] = {}
        for raw, kind in codes.items():
            if kind not in kinds:
                raise ValueError(f"{CONFIG}: {source_id} {raw}: {kind!r} is not one of {kinds}")
            mapped[norm(str(raw))] = str(kind)
        out[str(source_id)] = mapped
    return out


@cache
def load(config_dir: Path | None = None) -> dict[str, dict[str, str]]:
    return parse(_load(CONFIG, config_dir))


def kind_for(raw: str | None, codes: Mapping[str, str]) -> str | None:
    if not raw:
        return None
    key = norm(raw)
    if key in codes:
        return codes[key]
    stripped = _DIGITS.sub("", key).rstrip()
    return codes.get(stripped) if stripped and stripped != key else None


@dataclass(frozen=True)
class ClassRule:
    """One line of a rule set: outcome (a judgment_class or DROP) when `pattern` is found in
    the entry's document type (field type) or its index text (field text)."""

    outcome: str
    field: str
    pattern: re.Pattern[str]


def parse_classes(data: Mapping[str, Any]) -> dict[str, tuple[ClassRule, ...]]:
    """{source_id prefix: rules in order}; raises on an unknown class or field."""
    classes = (*VOCABULARIES[("judgment_lien_filing", "judgment_class")], DROP)
    out: dict[str, tuple[ClassRule, ...]] = {}
    for prefix, rules in (data.get("rule_sets") or {}).items():
        parsed = []
        for r in rules:
            if r["class"] not in classes or r["in"] not in ("type", "text"):
                raise ValueError(f"{CLASSES}: {prefix}: bad rule {r!r}")
            parsed.append(ClassRule(r["class"], r["in"], re.compile(r["pattern"])))
        out[str(prefix)] = tuple(parsed)
    return out


@cache
def load_classes(config_dir: Path | None = None) -> dict[str, tuple[ClassRule, ...]]:
    return parse_classes(_load(CLASSES, config_dir))


def judgment_class(row: Mapping[str, Any],
                   rule_sets: Mapping[str, tuple[ClassRule, ...]]) -> str | None:  # fmt: skip
    """What the entry prints the judgment to be: a judgment_class, DROP, UNCLEAR when no rule
    of its rule set matches, or None when no rule set covers the source."""
    source_id = str(row.get("source_id") or "")
    rules = next((r for p, r in rule_sets.items() if source_id.startswith(p)), None)
    if rules is None:
        return None
    printed = {"type": norm(str(row.get("doc_type_raw") or "")),
               "text": norm(str(row.get("legal_desc_raw") or ""))}  # fmt: skip
    return next((r.outcome for r in rules if r.pattern.search(printed[r.field])), UNCLEAR)


def index_reference(row: Mapping[str, Any]) -> str | None:
    parts = []
    book, page = row.get("book"), row.get("page")
    if book and page:
        prefix = f"{row['book_type']} " if row.get("book_type") else ""
        parts.append(f"{prefix}{book}/{page}")
    if row.get("instrument_number"):
        parts.append(f"instrument {row['instrument_number']}")
    return " ".join(parts) or None


def cited(refs: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], list[str]]:
    """{(from_uid, ref_type): [to_uid, ...]} of instrument_ref rows, sorted, no self refs."""
    out: dict[tuple[str, str], set[str]] = {}
    for r in refs:
        frm, to, kind = r.get("from_uid"), r.get("to_uid"), r.get("ref_type")
        if frm and to and kind and frm != to:
            out.setdefault((str(frm), str(kind)), set()).add(str(to))
    return {k: sorted(v) for k, v in out.items()}


def filings(
    instruments: Iterable[Mapping[str, Any]],
    config: Mapping[str, Mapping[str, str]],
    refs: Mapping[tuple[str, str], list[str]] | None = None,
    classes: Mapping[str, tuple[ClassRule, ...]] | None = None,
) -> Iterator[dict[str, Any]]:
    """judgment_lien_filing rows (without row_id and load columns) for instrument rows; refs
    (cited()) ties a renewal, revival or assignment to the judgment it cites; classes are the
    shipped rule sets unless given."""
    seen: set[tuple[str, str]] = set()
    rule_sets = load_classes() if classes is None else classes
    for row in instruments:
        codes = config.get(str(row.get("source_id")))
        if codes is None:
            continue
        kind = kind_for(row.get("doc_type_raw"), codes)
        county = str(row.get("jurisdiction") or "")
        uid = row.get("instrument_uid")
        if kind is None or not _FIPS.fullmatch(county) or row.get("recorded_on") is None:
            continue
        if not uid:
            continue
        label = judgment_class(row, rule_sets)
        if label == DROP:
            continue
        ref_type = CITED_BY.get(kind)
        targets = [uid] if ref_type is None else (refs or {}).get((uid, ref_type), [])
        for judgment_uid in targets:
            if (judgment_uid, uid) in seen:
                continue
            seen.add((judgment_uid, uid))
            yield {"judgment_uid": judgment_uid, "county_fips": county, "venue": "land_records",
                   "filing_kind": kind, "filed_on": row["recorded_on"], "instrument_uid": uid,
                   "judgment_class": label, "index_reference": index_reference(row),
                   **{k: row[k] for k in PROVENANCE}}  # fmt: skip


def from_fetch(by_table: Mapping[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """The filings for one fetch's normalized rows (equity.ingest.load_fetched)."""
    rows = by_table.get("instrument") or []
    if not rows:
        return []
    config = load()
    if not any(str(r.get("source_id")) in config for r in rows[:1]):
        return []
    return list(filings(rows, config, cited(by_table.get("instrument_ref") or [])))


def _read(con: duckdb.DuckDBPyConnection, path: Path) -> list[dict[str, Any]]:
    have = {r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)",
                                      [str(path)]).fetchall()}  # fmt: skip
    cols = ", ".join(c if c in have else f"NULL AS {c}" for c in INSTRUMENT_COLS)
    q = f"SELECT {cols} FROM read_parquet(?)"  # noqa: S608 - fixed column names
    if "superseded_at" in have:
        q += " WHERE superseded_at IS NULL"
    cur = con.execute(q, [str(path)])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def parts(lake: Path, source_id: str) -> list[Path]:
    return sorted((lake / source_id / "instrument").glob("*.parquet"))


def lake_refs(con: duckdb.DuckDBPyConnection, lake: Path,
              source_id: str) -> dict[tuple[str, str], list[str]]:  # fmt: skip
    """cited() of the source's current instrument_ref rows of the ref types CITED_BY uses."""
    files = sorted(str(p) for p in (lake / source_id / "instrument_ref").glob("*.parquet"))
    if not files:
        return {}
    src = "read_parquet(?, union_by_name=true)"
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}", [files]).fetchall()}  # noqa: S608
    if not set(REF_COLS) <= have:
        return {}
    q = (
        f"SELECT from_uid, to_uid, ref_type FROM {src} WHERE ref_type IN "  # noqa: S608
        "(SELECT unnest(?))" + (" AND superseded_at IS NULL" if "superseded_at" in have else "")
    )
    rows = con.execute(q, [files, sorted(set(CITED_BY.values()))]).fetchall()
    return cited(dict(zip(REF_COLS, r, strict=True)) for r in rows)


def backfill(lake: Path = LAKE, only: list[str] | None = None,
             log: Any = print) -> dict[str, int]:  # fmt: skip
    """Write judgment_lien_filing Parquet beside each listed source's instrument parts."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import system_clock
    from equity.schema.migrate import connect, migrate

    config = load()
    written: dict[str, int] = {}
    reader = duckdb.connect()
    with tempfile.TemporaryDirectory(prefix="equity-jlf-") as tmp:
        writer = connect(str(Path(tmp) / "w.duckdb"))  # one migrated database, emptied per part
        migrate(writer, system_clock)
        for source_id in sorted(only or config):
            if source_id not in config:
                raise SystemExit(f"{source_id}: not in config/{CONFIG}")
            out_dir = lake / source_id / "judgment_lien_filing"
            refs = (
                lake_refs(reader, lake, source_id)
                if set(config[source_id].values()) & set(CITED_BY)
                else {}
            )
            for part in parts(lake, source_id):
                rows = list(filings(_read(reader, part), config, refs))
                target = out_dir / part.name
                if not rows:
                    target.unlink(missing_ok=True)
                    continue
                writer.execute("DELETE FROM judgment_lien_filing")
                load_bulk(writer, "judgment_lien_filing", rows, system_clock)
                out_dir.mkdir(parents=True, exist_ok=True)
                writer.execute(
                    f"COPY (SELECT * FROM judgment_lien_filing ORDER BY row_id) TO "  # noqa: S608
                    f"'{target.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"
                )
                written[source_id] = written.get(source_id, 0) + len(rows)
            log(f"{source_id}: {written.get(source_id, 0)} filings")
        writer.close()
    return written


def counts(lake: Path = LAKE) -> list[tuple[str, str, str, int, Any, Any]]:
    """(county_fips, source_id, filing_kind, filings, first filed_on, last filed_on)."""
    files = sorted(lake.glob("*/judgment_lien_filing/*.parquet"))
    if not files:
        return []
    con = duckdb.connect()
    q = ("SELECT county_fips, source_id, filing_kind, count(*), min(filed_on), max(filed_on) "
         "FROM read_parquet(?, union_by_name=true) WHERE venue = 'land_records' "
         "AND superseded_at IS NULL GROUP BY ALL ORDER BY ALL")  # fmt: skip
    return [tuple(r) for r in con.execute(q, [[str(f) for f in files]]).fetchall()]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.judgment_filings")
    ap.add_argument("command", choices=("backfill", "counts"))
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help="a source_id from config/judgment_filings.yaml (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    if args.command == "backfill":
        backfill(args.lake, args.source)
        return 0
    print("county_fips\tsource_id\tfiling_kind\tfilings\tfirst\tlast")
    for row in counts(args.lake):
        print("\t".join(str(v) for v in row))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
