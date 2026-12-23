"""Registrations of federal judgments in another district (28 U.S.C. 1963), from
CourtListener's docket bulk file.

A money judgment of one district court is enforced in another by registering it there: the
clerk opens a miscellaneous docket and enters the cause ("28:1963 Registration of judgment
from another district", "Registration of Foreign Judgment"). CourtListener's quarterly docket
file (config/courts_federal/us.courtlistener.judgment_registrations.yaml) carries that cause on
each docket row; it has no docket entries.

Kept: every district-court docket whose cause matches the config's cause_pattern (or whose
court and case type the config lists). Each becomes one court_case (case_type
'judgment_registration', case_uid courtlistener:<docket id>), a plaintiff and a defendant from
the caption (split once at the first " v. "), and, where the docket has a filing date and its
court a county (court_counties), one judgment_lien_filing: venue court, kind
foreign_registration, filed on the docket's filing date.

Link (rule registrations.caption_cites_case v1): when the caption names exactly one other
district court and exactly one civil case number, the FJC IDB money judgments in the lake of
that court and docket are looked up when the snapshot is extracted; exactly one gives the
filing its judgment_uid and a clock_event 'registered_other_district' on that judgment.
Otherwise the filing's judgment_uid is the registration's own (courtlistener:<id>:registered):
unlinked, never guessed.

The 5 GB bz2 snapshot is read in byte ranges and decompressed as it arrives
(courtlistener_dockets.stream_lines); one pass writes the kept rows, cut to the columns used,
to a small local extract.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.courtlistener_dockets import SNAPSHOT as DOCKETS_SNAPSHOT
from equity.adapters.federal.courtlistener_dockets import (
    nature_code,
    parse_docket,
    read_rows,
    snapshot_date,
    split_caption,
    stream_lines,
)
from equity.adapters.federal.fjc_idb import iso_date, list_bucket, strip_et_al
from equity.adapters.http import RangeClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_federal/us.courtlistener.judgment_registrations.yaml"
RULE = "registrations.caption_cites_case"
RULE_VERSION = 1
LAKE = Path("data") / "lake"
FJC_SOURCES = ("us.fjc.idb.civil_judgments", "us.fjc.idb.direct.civil_judgments")
# The columns kept in the extract (and so in each fetched body).
COLUMNS = ("id", "court_id", "docket_number", "docket_number_core", "cause", "nature_of_suit",
           "case_name", "case_name_full", "date_filed", "date_terminated")  # fmt: skip
_DIRECTIONS = {"N": "Northern", "S": "Southern", "E": "Eastern", "W": "Western",
               "M": "Middle", "C": "Central"}  # fmt: skip
_SHORT = re.compile(r"^(?:([NSEWMC])\.)?D\.\s+(.+)$")
# A civil case number as a caption writes it: [office:]yy-cv-number, yy-c-number, yy civ n.
_CASE_NO = re.compile(
    r"(?<![\w:])(?:(\d{1,2})\s*:\s*)?(\d{2})\s*-?\s*(?:cv|civ|c)\.?\s*-?\s*(\d{1,6})(?!\d)",
    re.IGNORECASE,
)

# (court, docket core) -> [(office, judgment_uid)] for the cited dockets.
JudgmentIndex = Mapping[tuple[str, str], list[tuple[str, str]]]
Cited = tuple[str, str | None, str]  # (court id, office or None, docket core)


@dataclass(frozen=True)
class RegistrationsConfig:
    source_id: str
    bucket: str
    prefix: str
    chunk_bytes: int
    cause: re.Pattern[str]
    case_types: Mapping[str, frozenset[str]]
    court_counties: Mapping[str, str]
    districts: Mapping[str, tuple[str, ...]]  # court id -> name forms
    district_re: re.Pattern[str]  # any name form of any district
    by_form: Mapping[str, str]  # name form (lower case, spaces collapsed) -> court id
    terms: Mapping[str, Any]


def name_forms(short: str, citation: str) -> tuple[str, ...]:
    """'S.D. Florida', 'S.D. Fla.' -> those two and 'Southern District of Florida';
    'D. Alaska' also reads 'District of Alaska'; any other name as given."""
    forms = [" ".join(short.split()), " ".join(citation.split())]
    m = _SHORT.match(forms[0])
    if m is not None:
        lead = f"{_DIRECTIONS[m.group(1)]} " if m.group(1) else ""
        forms.append(f"{lead}District of {m.group(2)}")
    return tuple(dict.fromkeys(f for f in forms if f))


def parse(d: Mapping[str, Any]) -> RegistrationsConfig:
    counties = {str(k).lower(): str(v) for k, v in (d.get("court_counties") or {}).items()}
    for court, fips in counties.items():
        if not re.fullmatch(r"\d{5}", fips):
            raise ValueError(f"{CONFIG}: court_counties.{court} must be a 5-digit FIPS")
    districts = {str(k).lower(): name_forms(str(v[0]), str(v[1]))
                 for k, v in (d.get("districts") or {}).items()}  # fmt: skip
    if not districts:
        raise ValueError(f"{CONFIG}: districts must be a non-empty mapping")
    case_types = {str(k).lower(): frozenset(str(t).lower() for t in v)
                  for k, v in (d.get("registration_case_types") or {}).items()}  # fmt: skip
    by_form = {" ".join(f.lower().split()): court
               for court, forms in districts.items() for f in forms}  # fmt: skip
    alts = "|".join(re.escape(f).replace(r"\ ", r"\s+")
                    for f in sorted(by_form, key=lambda f: (-len(f), f)))  # fmt: skip
    return RegistrationsConfig(
        source_id=d["source_id"],
        bucket=d["bucket"],
        prefix=d["prefix"],
        chunk_bytes=int(d["chunk_bytes"]),
        cause=re.compile(d["cause_pattern"], re.IGNORECASE),
        case_types=case_types,
        court_counties=counties,
        districts=districts,
        district_re=re.compile(rf"(?<![A-Za-z.])(?:{alts})(?![A-Za-z])", re.IGNORECASE),
        by_form=by_form,
        terms=dict(d["terms"]),
    )


@cache
def load_config() -> RegistrationsConfig:
    import yaml

    return parse(yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8")))


def is_registration(row: Mapping[str, str], cfg: RegistrationsConfig) -> bool:
    """The docket's cause says it registers a judgment (or the config lists its case type)."""
    if cfg.cause.search(row.get("cause") or ""):
        return True
    parsed = parse_docket(row)
    court = (row.get("court_id") or "").strip().lower()
    return parsed is not None and parsed[2] in cfg.case_types.get(court, frozenset())


def caption_texts(row: Mapping[str, str]) -> list[str]:
    """The case name and the full case name, spaces collapsed, blanks and repeats dropped."""
    texts = [" ".join((row.get(c) or "").split()) for c in ("case_name", "case_name_full")]
    return list(dict.fromkeys(t for t in texts if t))


def cited_case(row: Mapping[str, str], cfg: RegistrationsConfig) -> Cited | None:
    """The original case the caption (case name and full case name) cites: exactly one
    district court other than the registering one, and exactly one civil case number; None
    otherwise."""
    text = " | ".join(caption_texts(row))
    courts = {cfg.by_form[" ".join(m.group(0).lower().split())]
              for m in cfg.district_re.finditer(text)}  # fmt: skip
    numbers = {(m.group(1), m.group(2), m.group(3)) for m in _CASE_NO.finditer(text)}
    own = (row.get("court_id") or "").strip().lower()
    if len(courts) != 1 or len(numbers) != 1:
        return None
    court = next(iter(courts))
    if court == own:
        return None
    office, yy, number = next(iter(numbers))
    return court, (str(int(office)) if office else None), f"{yy}{number[-5:].zfill(5)}"


def as_cited(value: Any) -> Cited | None:
    """A cited case as stored in the extract ([court, office, core]), or None."""
    if not value:
        return None
    court, office, core = value
    return str(court), (str(office) if office else None), str(core)


def candidates(cited: Cited, index: JudgmentIndex) -> list[str]:
    """The judgment uids of the cited docket (any office when the caption gives none)."""
    court, office, core = cited
    return sorted({uid for off, uid in index.get((court, core), [])
                   if office is None or off == office})  # fmt: skip


def lake_judgments(lake: Path, cited: Iterable[tuple[str, str]]) -> JudgmentIndex:
    """FJC IDB money judgments in the lake on the cited (court, docket core) pairs."""
    import duckdb

    wanted = sorted(set(cited))
    out: dict[tuple[str, str], list[tuple[str, str]]] = {}
    files = {t: [str(p) for s in FJC_SOURCES for p in sorted((lake / s / t).glob("*.parquet"))]
             for t in ("court_case", "judgment")}  # fmt: skip
    if not wanted or not files["court_case"] or not files["judgment"]:
        return out
    con = duckdb.connect()
    con.execute("CREATE TEMP TABLE w (court VARCHAR, core VARCHAR)")
    con.executemany("INSERT INTO w VALUES (?, ?)", [list(k) for k in wanted])
    rows = con.execute(
        """
        SELECT w.court, w.core, split_part(c.case_number_norm, ':', 1), j.judgment_uid
        FROM read_parquet(?, union_by_name = true) c
        JOIN read_parquet(?, union_by_name = true) j
          ON j.case_uid = c.case_uid AND j.source_id = c.source_id
        JOIN w ON c.court_id = 'us.' || w.court
              AND split_part(c.case_number_norm, ':', 2) = w.core
        WHERE c.superseded_at IS NULL AND j.superseded_at IS NULL
        ORDER BY ALL
        """,
        [files["court_case"], files["judgment"]],
    ).fetchall()
    con.close()
    for court, core, office, uid in rows:
        out.setdefault((court, core), []).append((office, uid))
    return out


class CourtListenerJudgmentRegistrations(Adapter):
    source_id: ClassVar[str] = "us.courtlistener.judgment_registrations"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("case_name", "case_name_full")
    cache_dir: ClassVar[Path] = Path("data") / "work" / "us_courtlistener_judgment_registrations"

    def __init__(
        self,
        client: RangeClient | None = None,
        judgments: Callable[[Iterable[tuple[str, str]]], JudgmentIndex] | None = None,
    ) -> None:
        """judgments: the FJC judgments on cited (court, docket core) pairs (default: the lake)."""
        self.config = load_config()
        self.client = client or RangeClient(min_interval_s=2.0, timeout_s=600.0)
        self.judgments = judgments or (lambda keys: lake_judgments(LAKE, keys))

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": "us",
            "access_method": "bulk",
            "base_url": self.config.bucket + self.config.prefix,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    # -- the bucket ---------------------------------------------------------------------
    def snapshots(self) -> list[tuple[str, int]]:
        """(key, size) of every dockets snapshot in the bucket, oldest first."""
        found: list[tuple[str, int]] = []
        token: str | None = None
        while True:
            params = {"list-type": "2", "prefix": self.config.prefix}
            if token:
                params["continuation-token"] = token
            resp = self.client.get(self.config.bucket, params)
            if resp.status != 200:
                raise ValueError(f"S3 listing: HTTP {resp.status}")
            xml = resp.content.decode("utf-8")
            found += [(k, n) for k, n in list_bucket(xml) if DOCKETS_SNAPSHOT.search("/" + k)]
            nxt = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", xml)
            if not nxt:
                return sorted(found, key=lambda kn: (snapshot_date(kn[0]), kn[0]))
            token = nxt.group(1)

    def latest(self) -> tuple[str, int]:
        snaps = [s for s in self.snapshots() if s[1] > 0]
        if not snaps:
            raise ValueError("no dockets snapshot in the bucket")
        return snaps[-1]

    def partitions(self) -> Iterator[dict[str, str]]:
        key, size = self.latest()
        yield {"key": key, "size": str(size)}

    # -- the local extract --------------------------------------------------------------
    def _extract_dir(self, key: str) -> Path:
        return self.cache_dir / Path(key).name.removesuffix(".csv.bz2")

    def extract(self, key: str, size: int) -> Path:
        """One streamed pass over the snapshot: registrations (with their links) to rows.jsonl."""
        out = self._extract_dir(key)
        if (out / "_manifest.json").exists():
            return out
        cfg = self.config
        retrieved_at = self.client.now()
        counts = {"rows": 0, "bad_rows": 0, "registrations": 0, "cited": 0, "linked": 0,
                  "ambiguous": 0}  # fmt: skip
        kept: list[dict[str, Any]] = []
        for row in read_rows(stream_lines(self.client, cfg.bucket + key, size, cfg.chunk_bytes)):
            counts["rows"] += 1
            if row is None:
                counts["bad_rows"] += 1
                continue
            if not is_registration(row, cfg):
                continue
            counts["registrations"] += 1
            slim: dict[str, Any] = {c: row.get(c) or "" for c in COLUMNS}
            cited = cited_case(row, cfg)
            slim["cited"] = list(cited) if cited is not None else None
            counts["cited"] += int(cited is not None)
            kept.append(slim)
        index = self.judgments([(r["cited"][0], r["cited"][2]) for r in kept if r["cited"]])
        for r in kept:
            cited = as_cited(r["cited"])
            uids = candidates(cited, index) if cited is not None else []
            r["judgment_uids"] = uids
            counts["linked"] += int(len(uids) == 1)
            counts["ambiguous"] += int(len(uids) > 1)
        tmp = out.with_name(out.name + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        with (tmp / "rows.jsonl").open("w", encoding="utf-8") as fh:
            for r in kept:
                fh.write(canonical_json(r).decode("utf-8") + "\n")
        manifest = {"key": key, "size": size, "retrieved_at": retrieved_at.isoformat(),
                    "rule": f"{RULE} v{RULE_VERSION}", **counts}  # fmt: skip
        (tmp / "_manifest.json").write_text(json.dumps(manifest, sort_keys=True))
        shutil.rmtree(out, ignore_errors=True)
        tmp.replace(out)
        return out

    # -- fetching -----------------------------------------------------------------------
    def fetch(self, request: FetchRequest) -> Fetched:
        """params: key (from partitions); size (else looked up); limit (fixtures)."""
        p = request.params
        key = p["key"]
        size = int(p["size"]) if "size" in p else dict(self.snapshots())[key]
        out = self.extract(key, size)
        manifest = json.loads((out / "_manifest.json").read_text())
        lines = (out / "rows.jsonl").read_text(encoding="utf-8").splitlines()
        if "limit" in p:
            lines = lines[: int(p["limit"])]
        else:
            shutil.rmtree(out, ignore_errors=True)  # one partition: free the disk
        body = canonical_json({"key": key, "rule": manifest["rule"],
                               "rows": [json.loads(line) for line in lines]})  # fmt: skip
        at = datetime.fromisoformat(manifest["retrieved_at"])
        return Fetched(self.source_id, f"{self.config.bucket}{key}#registrations", at, 200, body,
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Live: the bucket still lists a dockets snapshot."""
        try:
            key, size = self.latest()
        except (ValueError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), f"{key} ({size} bytes)",
                            (Path(key).name,))  # fmt: skip

    # -- normalizing --------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        rows: list[dict[str, Any]] = json.loads(fetched.content)["rows"]
        for r in sorted(rows, key=lambda r: (len(r.get("id", "")), r.get("id", ""))):
            ident = (r.get("id") or "").strip()
            court = (r.get("court_id") or "").strip().lower()
            parsed = parse_docket(r)
            if not (ident and court) or parsed is None or not is_registration(r, cfg):
                continue
            office, _, _, core = parsed
            uid = f"courtlistener:{ident}"
            county = cfg.court_counties.get(court)
            ctx = RecordContext(fetched, county or court, ident, "courtlistener_docket", r)
            yield ctx.source_record()
            filed = iso_date(r.get("date_filed"))
            closed = iso_date(r.get("date_terminated"))
            docket_no = " ".join((r.get("docket_number") or "").split())
            yield ctx.fact(
                "court_case", case_uid=uid, court_id=f"us.{court}", case_number_raw=docket_no,
                case_number_norm=f"{office}:{core}", case_type="judgment_registration",
                nature_of_suit=nature_code(r.get("nature_of_suit")), filed_on=filed,
                closed_on=closed if closed is not None and (filed is None or closed >= filed)
                else None, status=None,
            )  # fmt: skip
            sides = split_caption(r.get("case_name") or "") or split_caption(
                r.get("case_name_full") or ""
            )
            if sides is not None:
                for role, raw in zip(("plaintiff", "defendant"), sides, strict=True):
                    yield from self._party(ctx, uid, role, raw)
            if filed is None:
                continue
            uids = r.get("judgment_uids") or []
            linked = uids[0] if len(uids) == 1 else None
            if county is not None:
                yield ctx.fact(
                    "judgment_lien_filing", judgment_uid=linked or f"{uid}:registered",
                    county_fips=county, venue="court", filing_kind="foreign_registration",
                    filed_on=filed, instrument_uid=None, index_reference=docket_no,
                )  # fmt: skip
            if linked is not None:
                yield ctx.fact(
                    "clock_event", judgment_uid=linked, event="registered_other_district",
                    event_date=filed, related_case_uid=uid,
                    note=f"{RULE} v{RULE_VERSION}: caption cites the judgment's docket",
                )  # fmt: skip

    def _party(self, ctx: RecordContext, uid: str, role: str, raw: str) -> Iterator[NormalizedRow]:
        name = strip_et_al(raw) or raw
        nc = classify(name)
        party_id = stable_id(self.source_id, uid, role, clean(name))
        yield ctx.fact(
            "party", party_id=party_id, raw_name=raw, party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
