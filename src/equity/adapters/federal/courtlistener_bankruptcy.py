"""National history of named bankruptcy debtors, from CourtListener's docket bulk file.

The bankruptcy screen (equity.matching.bankruptcy) read only the CM/ECF RSS feeds, which hold
about a day of entries: a debtor in an older or ongoing case was invisible, and the Arkansas,
Maryland, New Mexico and Utah courts have no feed the repo may read. CourtListener's quarterly
docket file (config/courts_federal/us.courtlistener.bankruptcy_dockets.yaml) holds the
bankruptcy dockets of every court, with the debtor's name as the case name.

Kept: dockets of a bankruptcy court (config `courts`) whose number reads as a CM/ECF
bankruptcy case (ecf_rss.parse_case on "<number> <caption>": a typed number other than 'bk',
or an untyped number with an "A v. B" caption, is an adversary or miscellaneous proceeding)
and whose docket year is first_year or later. Each case becomes one court_case (case_type 'bk',
the PACER court id, the RSS adapter's case_uid, filed / terminated dates; no chapter: the file
has none), its petition and closing as bankruptcy_event rows, and a debtor party per name in
the caption, split as ecf_rss.caption_parties splits
an RSS caption. Several CourtListener dockets for one case become one court_case: the earliest
filing date, and a termination date only when every copy has one (else the case reads open).

The 5 GB bz2 snapshot is streamed once per quarter (courtlistener_dockets.stream_lines); the
kept rows, cut to the columns used, go to a local extract split by docket year and shard, and
each lake partition reads one file of it.
"""

from __future__ import annotations

import json
import re
import shutil
import zlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import IO, Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.courtlistener_dockets import SNAPSHOT as DOCKETS_SNAPSHOT
from equity.adapters.federal.courtlistener_dockets import (
    docket_year,
    read_rows,
    snapshot_date,
    stream_lines,
)
from equity.adapters.federal.ecf_rss import caption_parties, parse_case
from equity.adapters.federal.fjc_idb import iso_date, list_bucket
from equity.adapters.http import RangeClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_federal/us.courtlistener.bankruptcy_dockets.yaml"
# The columns kept in the extract (and so in each fetched body): checked on the live file.
COLUMNS = ("id", "court_id", "docket_number", "case_name", "case_name_full", "date_filed",
           "date_terminated")  # fmt: skip
_IN_RE = re.compile(r"^\s*(?:in\s+re|in\s+the\s+matter\s+of)\s*:?\s+", re.IGNORECASE)


@dataclass(frozen=True)
class BankruptcyConfig:
    source_id: str
    bucket: str
    prefix: str
    first_year: int
    shards: int
    chunk_bytes: int
    courts: frozenset[str]
    aliases: Mapping[str, str]
    terms: Mapping[str, Any]


@cache
def load_config() -> BankruptcyConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    return BankruptcyConfig(
        source_id=d["source_id"],
        bucket=d["bucket"],
        prefix=d["prefix"],
        first_year=int(d["first_year"]),
        shards=int(d["shards"]),
        chunk_bytes=int(d["chunk_bytes"]),
        courts=frozenset(str(c).lower() for c in d["courts"]),
        aliases={str(k).lower(): str(v).lower() for k, v in (d.get("aliases") or {}).items()},
        terms=dict(d["terms"]),
    )


def debtor_caption(row: Mapping[str, str]) -> str:
    """The case name ('In re' dropped), else the full case name; '' when both are blank."""
    for col in ("case_name", "case_name_full"):
        text = " ".join((row.get(col) or "").split())
        if text:
            return _IN_RE.sub("", text)
    return ""


@dataclass(frozen=True)
class BkCase:
    court: str  # PACER court id ('azb', not CourtListener's 'arb')
    office: str
    yy: str
    number: str
    caption: str

    @property
    def case_number_norm(self) -> str:
        return f"{self.office}:{self.yy}-bk-{int(self.number):05d}"

    @property
    def case_uid(self) -> str:
        """The RSS adapter's case_uid for the same case (ecf_rss.ECFRecentEntries)."""
        return f"{self.court}:{self.case_number_norm}"

    def shard(self, shards: int) -> int:
        return zlib.crc32(self.case_uid.encode()) % shards


def bk_case(row: Mapping[str, str], cfg: BankruptcyConfig) -> BkCase | None:
    """The bankruptcy case of a docket row; None for another court, an adversary or
    miscellaneous proceeding, or a number in no CM/ECF form."""
    court = (row.get("court_id") or "").strip().lower()
    if court not in cfg.courts:
        return None
    caption = debtor_caption(row)
    number = " ".join((row.get("docket_number") or "").split())
    parsed = parse_case(f"{number} {caption}", bankruptcy_court=True) if number else None
    if parsed is None or parsed[2] != "bk":
        return None
    office, yy, _, num, _ = parsed
    return BkCase(cfg.aliases.get(court, court), office, yy, num, caption)


def list_snapshots(client: RangeClient, cfg: BankruptcyConfig) -> list[tuple[str, int]]:
    """(key, size) of every dockets snapshot in the bucket, oldest first."""
    found: list[tuple[str, int]] = []
    token: str | None = None
    while True:
        params = {"list-type": "2", "prefix": cfg.prefix}
        if token:
            params["continuation-token"] = token
        resp = client.get(cfg.bucket, params)
        if resp.status != 200:
            raise ValueError(f"S3 listing: HTTP {resp.status}")
        xml = resp.content.decode("utf-8")
        found += [(k, s) for k, s in list_bucket(xml) if DOCKETS_SNAPSHOT.search("/" + k)]
        nxt = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", xml)
        if not nxt:
            return sorted(found, key=lambda ks: (snapshot_date(ks[0]), ks[0]))
        token = nxt.group(1)


class CourtListenerBankruptcyDockets(Adapter):
    source_id: ClassVar[str] = "us.courtlistener.bankruptcy_dockets"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("case_name", "case_name_full")
    cache_dir: ClassVar[Path] = Path("data") / "work" / "us_courtlistener_bankruptcy_dockets"

    def __init__(self, client: RangeClient | None = None) -> None:
        self.config = load_config()
        self.client = client or RangeClient(min_interval_s=1.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "bankruptcy",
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
    def latest(self) -> tuple[str, int]:
        snaps = [s for s in list_snapshots(self.client, self.config) if s[1] > 0]
        if not snaps:
            raise ValueError("no dockets snapshot in the bucket")
        return snaps[-1]

    def partitions(self) -> Iterator[dict[str, str]]:
        key, size = self.latest()
        for year in range(self.config.first_year, snapshot_date(key).year + 1):
            for shard in range(self.config.shards):
                yield {"key": key, "size": str(size), "year": str(year), "shard": str(shard)}

    # -- the local extract --------------------------------------------------------------
    def _extract_dir(self, key: str) -> Path:
        return self.cache_dir / Path(key).name.removesuffix(".csv.bz2")

    def extract(self, key: str, size: int) -> Path:
        """One streamed pass over the snapshot: kept dockets to <year>-<shard>.jsonl files."""
        out = self._extract_dir(key)
        if (out / "_manifest.json").exists():
            return out
        cfg, snap = self.config, snapshot_date(key)
        retrieved_at = self.client.now()
        tmp = out.with_name(out.name + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        files: dict[str, IO[str]] = {}
        counts = {"rows": 0, "bad_rows": 0, "court": 0, "not_a_case": 0, "before_first_year": 0,
                  "kept": 0}  # fmt: skip
        lines = stream_lines(self.client, cfg.bucket + key, size, cfg.chunk_bytes)
        try:
            for row in read_rows(lines):
                counts["rows"] += 1
                if row is None:
                    counts["bad_rows"] += 1
                    continue
                if (row.get("court_id") or "").strip().lower() not in cfg.courts:
                    continue
                counts["court"] += 1
                case = bk_case(row, cfg)
                if case is None:
                    counts["not_a_case"] += 1
                    continue
                year = docket_year(case.yy, snap)
                if year < cfg.first_year:
                    counts["before_first_year"] += 1
                    continue
                name = f"{year}-{case.shard(cfg.shards)}"
                if name not in files:
                    files[name] = (tmp / f"{name}.jsonl").open("w", encoding="utf-8")
                slim = {c: row.get(c) or "" for c in COLUMNS}
                files[name].write(canonical_json(slim).decode("utf-8") + "\n")
                counts["kept"] += 1
        finally:
            for f in files.values():
                f.close()
        manifest = {"key": key, "size": size, "retrieved_at": retrieved_at.isoformat(), **counts}
        (tmp / "_manifest.json").write_text(json.dumps(manifest, sort_keys=True))
        shutil.rmtree(out, ignore_errors=True)
        tmp.replace(out)
        return out

    # -- fetching -----------------------------------------------------------------------
    def fetch(self, request: FetchRequest) -> Fetched:
        """params: key, year and shard (from partitions); size (else looked up); limit."""
        p, cfg = request.params, self.config
        key, year, shard = p["key"], int(p["year"]), int(p["shard"])
        size = int(p["size"]) if "size" in p else dict(list_snapshots(self.client, cfg))[key]
        out = self.extract(key, size)
        manifest = json.loads((out / "_manifest.json").read_text())
        path = out / f"{year}-{shard}.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        if "limit" in p:
            lines = lines[: int(p["limit"])]
        rows = [json.loads(line) for line in lines]
        last = year >= snapshot_date(key).year and shard >= self.config.shards - 1
        if last and "limit" not in p:
            shutil.rmtree(out, ignore_errors=True)  # the last partition: free the disk
        body = canonical_json({"key": key, "year": year, "shard": shard, "rows": rows})
        url = f"{self.config.bucket}{key}#docket_year={year}&shard={shard}"
        at = datetime.fromisoformat(manifest["retrieved_at"])
        return Fetched(self.source_id, url, at, 200, body, "application/json")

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
        rows: list[dict[str, str]] = json.loads(fetched.content)["rows"]
        by_case: dict[str, list[tuple[BkCase, dict[str, str]]]] = {}
        for r in sorted(rows, key=lambda r: (len(r.get("id", "")), r.get("id", ""))):
            case = bk_case(r, cfg)
            if case is not None and (r.get("id") or "").strip():
                by_case.setdefault(case.case_uid, []).append((case, r))
        for uid in sorted(by_case):
            yield from self._case(fetched, uid, by_case[uid])

    def _case(
        self, fetched: Fetched, uid: str, copies: list[tuple[BkCase, dict[str, str]]]
    ) -> Iterator[NormalizedRow]:
        ctxs = [RecordContext(fetched, c.court, r["id"].strip(), "courtlistener_docket", r)
                for c, r in copies]  # fmt: skip
        for ctx in ctxs:
            yield ctx.source_record()
        case, first = copies[0]
        filed_dates = [d for _, r in copies if (d := iso_date(r.get("date_filed"))) is not None]
        filed = min(filed_dates, default=None)
        ends = [iso_date(r.get("date_terminated")) for _, r in copies]
        closed = max(e for e in ends if e is not None) if None not in ends else None
        if closed is not None and filed is not None and closed < filed:
            closed = None
        yield ctxs[0].fact(
            "court_case", case_uid=uid, court_id=case.court,
            case_number_raw=" ".join(first["docket_number"].split()),
            case_number_norm=case.case_number_norm, case_type="bk", nature_of_suit=None,
            filed_on=filed, closed_on=closed, status=None,
        )  # fmt: skip
        # The case's dated events (bankruptcy_event): the petition (filing date) and the
        # termination; the file says no more (no discharge or dismissal, no chapter).
        for event, on in (("petition", filed), ("closed", closed)):
            if on is not None:
                yield ctxs[0].fact("bankruptcy_event", case_uid=uid, event=event, event_date=on,
                                   chapter_to=None)  # fmt: skip
        seen: set[str] = set()
        for ctx, (c, _) in zip(ctxs, copies, strict=True):
            for name, role in caption_parties("bk", c.caption):
                party_id = stable_id(self.source_id, uid, role, clean(name))
                if party_id in seen:
                    continue
                seen.add(party_id)
                nc = classify(name)
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
