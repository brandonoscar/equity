"""Recorded judgments in county land records as judgment_lien_filing rows. Offline."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

import duckdb
import pytest
import yaml

from equity import ingest, judgment_filings
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.rows import RecordContext
from equity.config import CONFIG_DIR
from equity.schema.enums import VOCABULARIES

AT = datetime(2026, 12, 1, tzinfo=UTC)
CODES = {"zz.rec": {"A/J": "abstract", "CERT COPY CRT JDGMNT": "certified_copy",
                    "JUDGMENT": "certified_copy", "100": "transcript"}}  # fmt: skip
CFG = judgment_filings.parse({"sources": CODES})


def _inst(uid: str, raw: str | None, *, county: str = "99001", on: date | None = date(2026, 11, 2),
          source: str = "zz.rec", **kw: Any) -> dict[str, Any]:  # fmt: skip
    return {"instrument_uid": uid, "instrument_number": kw.get("number"),
            "book_type": kw.get("book_type"), "book": kw.get("book"), "page": kw.get("page"),
            "doc_type_raw": raw, "recorded_on": on, "legal_desc_raw": None,
            "source_record_id": f"sr-{uid}",
            "source_id": source, "jurisdiction": county, "record_key": uid,
            "source_uri": "mem://rec", "retrieved_at": AT, "content_sha256": "0" * 64}  # fmt: skip


def test_parse_rejects_a_kind_outside_the_vocabulary() -> None:
    with pytest.raises(ValueError, match="not one of"):
        judgment_filings.parse({"sources": {"zz.rec": {"JUD": "recorded"}}})
    with pytest.raises(ValueError, match="non-empty"):
        judgment_filings.parse({"sources": {}})
    with pytest.raises(ValueError, match="must map"):
        judgment_filings.parse({"sources": {"zz.rec": []}})


def test_the_shipped_config_names_recorders_and_known_kinds() -> None:
    cfg = judgment_filings.load()
    kinds = set(VOCABULARIES[("judgment_lien_filing", "filing_kind")])
    recorders = "\n".join(p.read_text() for p in (CONFIG_DIR / "recorders").rglob("*.yaml"))
    for source_id, codes in cfg.items():
        assert set(codes.values()) <= kinds
        named = f"source_id: {source_id}" in recorders
        assert named or (CONFIG_DIR / "recorders" / f"{source_id}.yaml").exists(), source_id
    # Releases and satisfactions are never filings here: nothing ties them to one judgment.
    assert not {"satisfaction", "release", "partial_satisfaction"} & {
        k for codes in cfg.values() for k in codes.values()
    }


@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        ("A/J", "abstract"),
        ("cert  copy crt jdgmnt", "certified_copy"),  # case and spacing as the site prints it
        ("JUDGMENT1", "certified_copy"),  # Hernando's numbered repeat of a description
        ("100", "transcript"),  # an all-digit code matches exactly, never stripped to nothing
        ("1000", None),
        ("SATISFACTION", None),
        ("", None),
        (None, None),
    ],
)
def test_kind_for(raw: str | None, kind: str | None) -> None:
    assert judgment_filings.kind_for(raw, CFG["zz.rec"]) == kind


def test_index_reference() -> None:
    ref = judgment_filings.index_reference
    assert ref({"book_type": "OR", "book": "4779", "page": "216", "instrument_number": "7"}) == (
        "OR 4779/216 instrument 7"
    )
    assert ref({"book": "12", "page": "3"}) == "12/3"
    assert ref({"book": "12", "instrument_number": "9"}) == "instrument 9"
    assert ref({}) is None


def test_filings_one_row_per_recorded_judgment() -> None:
    rows = [
        _inst("zz.rec:1", "A/J", book_type="OPR", book="1", page="2", number="2026001"),
        _inst("zz.rec:1", "A/J"),  # the same instrument twice in a fetch: one filing
        _inst("zz.rec:2", "JUDGMENT1", number="2026002"),
        _inst("zz.rec:3", "SATISFACTION"),  # not listed: no filing
        _inst("zz.rec:4", "A/J", county="36"),  # a state, not a county: no filing
        _inst("zz.rec:5", "A/J", on=None),  # no recording date: no filing
        _inst("zz.other:6", "A/J", source="zz.other"),  # source not listed: no filing
    ]
    got = list(judgment_filings.filings(rows, CFG))
    assert [(r["judgment_uid"], r["filing_kind"], r["index_reference"]) for r in got] == [
        ("zz.rec:1", "abstract", "OPR 1/2 instrument 2026001"),
        ("zz.rec:2", "certified_copy", "instrument 2026002"),
    ]
    first = got[0]
    assert first["instrument_uid"] == first["judgment_uid"]
    assert (first["county_fips"], first["venue"], first["filed_on"]) == (
        "99001",
        "land_records",
        date(2026, 11, 2),
    )
    # The filing restates the instrument row, so it keeps that row's provenance.
    assert first["source_record_id"] == "sr-zz.rec:1"
    assert first["content_sha256"] == "0" * 64


class Rec(Adapter):
    source_id: ClassVar[str] = "zz.rec"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"

    def source_row(self) -> Mapping[str, Any]:
        return {"source_id": self.source_id, "kind": "fixture", "jurisdiction": "99001",
                "access_method": "fixture", "base_url": "mem://", "terms_summary": "t",
                "cost_model": "free"}  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        return Fetched(self.source_id, "mem://rec", AT, 200, b"{}", "json")

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        for n, raw in (("1", "A/J"), ("2", "DEED")):
            ctx = RecordContext(fetched, "99001", n, "doc", {"n": n})
            yield ctx.source_record()
            yield ctx.fact("instrument", instrument_uid=f"zz.rec:{n}", instrument_number=n,
                           book_type=None, book=None, page=None, doc_type_raw=raw,
                           doc_type="ABSTRACT_OF_JUDGMENT" if raw == "A/J" else "DEED",
                           recorded_on=date(2026, 11, 3))  # fmt: skip

    def health(self) -> HealthReport:  # pragma: no cover - not exercised offline
        return HealthReport(self.source_id, True, AT, "ok")


def test_ingest_writes_the_filings_of_a_listed_recorder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: CFG)
    db = str(tmp_path / "x.duckdb")
    stats = ingest.run(Rec(), db, tmp_path / "raw", [{}], log=lambda _: None)
    assert stats.by_table["judgment_lien_filing"] == 1
    con = duckdb.connect(db)
    assert con.execute("SELECT judgment_uid, county_fips, filing_kind, filed_on, "
                       "instrument_uid FROM judgment_lien_filing").fetchall() == [
        ("zz.rec:1", "99001", "abstract", date(2026, 11, 3), "zz.rec:1")]  # fmt: skip


def test_ingest_of_an_unlisted_source_writes_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: {})
    stats = ingest.run(Rec(), str(tmp_path / "x.duckdb"), tmp_path / "raw", [{}],
                       log=lambda _: None)  # fmt: skip
    assert "judgment_lien_filing" not in stats.by_table


def _lake_part(lake: Path, source: str, rows: list[dict[str, Any]], name: str = "00000") -> None:
    folder = lake / source / "instrument"
    folder.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t (instrument_uid VARCHAR, instrument_number VARCHAR, "
                "book_type VARCHAR, book VARCHAR, page VARCHAR, doc_type_raw VARCHAR, "
                "recorded_on DATE, legal_desc_raw VARCHAR, "
                "source_record_id VARCHAR, source_id VARCHAR, "
                "jurisdiction VARCHAR, record_key VARCHAR, source_uri VARCHAR, "
                "retrieved_at TIMESTAMPTZ, content_sha256 VARCHAR, "
                "superseded_at TIMESTAMPTZ)")  # fmt: skip
    for r in rows:
        con.execute(
            "INSERT INTO t VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [r[k] for k in judgment_filings.INSTRUMENT_COLS] + [r.get("superseded")],
        )
    con.execute(f"COPY t TO '{(folder / f'{name}.parquet').as_posix()}' (FORMAT parquet)")


def test_backfill_writes_filings_beside_the_instrument_parts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: CFG)
    lake = tmp_path / "lake"
    old = _inst("zz.rec:9", "A/J") | {"superseded": AT}  # a superseded version is not read
    _lake_part(lake, "zz.rec", [_inst("zz.rec:1", "A/J", book="5", page="6"),
                                _inst("zz.rec:2", "DEED"), old])  # fmt: skip
    _lake_part(lake, "zz.rec", [_inst("zz.rec:3", "DEED")], "00001")
    stale = lake / "zz.rec" / "judgment_lien_filing" / "00001.parquet"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"stale")
    assert judgment_filings.backfill(lake, log=lambda _: None) == {"zz.rec": 1}
    assert not stale.exists()  # a part with no filing keeps no file
    got = duckdb.connect().execute(
        "SELECT judgment_uid, filing_kind, index_reference, row_id IS NOT NULL, "
        "ingested_at IS NOT NULL FROM read_parquet(?)",
        [str(lake / "zz.rec" / "judgment_lien_filing" / "00000.parquet")]).fetchall()  # fmt: skip
    assert got == [("zz.rec:1", "abstract", "5/6", True, True)]
    assert judgment_filings.counts(lake) == [
        ("99001", "zz.rec", "abstract", 1, date(2026, 11, 2), date(2026, 11, 2))
    ]
    with pytest.raises(SystemExit, match="not in config"):
        judgment_filings.backfill(lake, ["zz.nope"], log=lambda _: None)


def test_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
              capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: CFG)
    lake = tmp_path / "lake"
    assert judgment_filings.counts(lake) == []
    _lake_part(lake, "zz.rec", [_inst("zz.rec:1", "JUDGMENT")])
    assert judgment_filings.main(["backfill", "--lake", str(lake), "--source", "zz.rec"]) == 0
    assert judgment_filings.main(["counts", "--lake", str(lake)]) == 0
    out = capsys.readouterr().out
    assert "99001\tzz.rec\tcertified_copy\t1" in out


CITING = judgment_filings.parse(
    {
        "sources": {
            "zz.rec": {
                "100": "transcript",
                "138": "renewal",
                "10A": "assignment",
                "REVIVAL": "revival",
            }
        }
    }
)


def test_a_renewal_or_assignment_is_a_filing_of_the_judgment_it_cites() -> None:
    refs = judgment_filings.cited(
        [
            {"from_uid": "zz.rec:2", "to_uid": "zz.rec:1", "ref_type": "extends"},
            {"from_uid": "zz.rec:3", "to_uid": "zz.rec:1", "ref_type": "assigns"},
            {"from_uid": "zz.rec:3", "to_uid": "zz.rec:9", "ref_type": "assigns"},  # two cited
            {"from_uid": "zz.rec:4", "to_uid": "zz.rec:1", "ref_type": "assigns"},  # wrong type
            {"from_uid": "zz.rec:6", "to_uid": "zz.rec:6", "ref_type": "extends"},  # itself
            {"from_uid": "zz.rec:7", "to_uid": None, "ref_type": "extends"},
        ]
    )
    rows = [
        _inst("zz.rec:1", "100"),
        _inst("zz.rec:2", "138", on=date(2026, 11, 20), number="2026020"),
        _inst("zz.rec:3", "10A"),
        _inst("zz.rec:4", "REVIVAL"),  # a revival needs an extends ref; it has assigns: no row
        _inst("zz.rec:5", "138"),  # cites nothing: no row
        _inst("zz.rec:6", "138"),
    ]
    got = list(judgment_filings.filings(rows, CITING, refs))
    assert [(r["judgment_uid"], r["instrument_uid"], r["filing_kind"]) for r in got] == [
        ("zz.rec:1", "zz.rec:1", "transcript"),
        ("zz.rec:1", "zz.rec:2", "renewal"),
        ("zz.rec:1", "zz.rec:3", "assignment"),
        ("zz.rec:9", "zz.rec:3", "assignment"),
    ]
    assert (got[1]["filed_on"], got[1]["index_reference"]) == (date(2026, 11, 20),
                                                               "instrument 2026020")  # fmt: skip
    # Without the refs a citing kind is never a filing of itself.
    assert [r["filing_kind"] for r in judgment_filings.filings(rows, CITING)] == ["transcript"]


def test_from_fetch_reads_the_fetch_refs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: CITING)
    got = judgment_filings.from_fetch({
        "instrument": [_inst("zz.rec:2", "138")],
        "instrument_ref": [{"from_uid": "zz.rec:2", "to_uid": "zz.rec:1", "ref_type": "extends"}],
    })  # fmt: skip
    assert [(r["judgment_uid"], r["filing_kind"]) for r in got] == [("zz.rec:1", "renewal")]


def test_backfill_ties_renewals_through_the_lake_refs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: CITING)
    lake = tmp_path / "lake"
    _lake_part(lake, "zz.rec", [_inst("zz.rec:1", "100"), _inst("zz.rec:2", "138")])
    refs = lake / "zz.rec" / "instrument_ref"
    refs.mkdir(parents=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE r AS SELECT * FROM (VALUES ('zz.rec:2', 'zz.rec:1', 'extends', "
                "NULL::TIMESTAMPTZ), ('zz.rec:2', 'zz.rec:8', 'extends', now())) "
                "t(from_uid, to_uid, ref_type, superseded_at)")  # fmt: skip
    con.execute(f"COPY r TO '{(refs / '0.parquet').as_posix()}' (FORMAT parquet)")
    assert judgment_filings.backfill(lake, log=lambda _: None) == {"zz.rec": 2}
    got = duckdb.connect().execute(
        "SELECT judgment_uid, instrument_uid, filing_kind FROM read_parquet(?) ORDER BY ALL",
        [str(lake / "zz.rec" / "judgment_lien_filing" / "00000.parquet")]).fetchall()  # fmt: skip
    assert got == [("zz.rec:1", "zz.rec:1", "transcript"), ("zz.rec:1", "zz.rec:2", "renewal")]


def test_the_shipped_citing_kinds_are_judgment_documents() -> None:
    cfg = judgment_filings.load()
    assert cfg["ny.erie.clerk_index"]["138"] == "renewal"
    assert cfg["ny.erie.clerk_index"]["10A"] == "assignment"
    assert cfg["tx.delta.recorder_index"]["ASSIGNEMENT OF JUDGMENT"] == "assignment"
    assert cfg["ca.san_mateo.recorder_index"]["APPLIC FOR & RENEWAL OF JDGMT"] == "renewal"
    # A generic RENEWAL or ASSIGNMENT code (mortgages, leases too) is never listed.
    assert not {"RENEWAL", "ASSIGNMENT", "ASG"} & {r for c in cfg.values() for r in c}


_JUDGMENT_ASSIGNMENT = r"\bASS?IGN|\bASGMT\b|\bASGT\b"
_JUDGMENT_WORD = r"JUDG|JDG|JDMT"


def _stored_raws(platform: str, code: str, spec: Mapping[str, Any]) -> set[str]:
    """What the adapter stores as doc_type_raw for a code: Tyler Self-Service the printed
    description; the day-index platforms (Helion) the type's name, else the code."""
    if platform == "tyler_selfservice":
        return {judgment_filings.norm(str(spec.get("desc") or ""))}
    return {judgment_filings.norm(str(spec.get("name") or code))}


def test_every_judgment_assignment_with_a_ref_is_listed_as_an_assignment() -> None:
    """Each recorder code whose type list names an assignment of a judgment and that loads
    with ref assigns is listed as `assignment` under the value the adapter stores; partial
    assignments are not (the vocabulary has no partial kind)."""
    cfg = judgment_filings.load()
    missing, seen = [], []
    for path in sorted((CONFIG_DIR / "recorders").rglob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        if not isinstance(data, dict) or not isinstance(data.get("codes"), dict):
            continue
        source_id, platform = str(data.get("source_id")), str(data.get("platform"))
        for code, spec in data["codes"].items():
            if not isinstance(spec, dict) or spec.get("ref") != "assigns":
                continue
            label = f"{code} {spec.get('desc') or spec.get('name') or ''}".upper()
            if not (re.search(_JUDGMENT_ASSIGNMENT, label) and re.search(_JUDGMENT_WORD, label)):
                continue
            if "PARTIAL" in label or "PTL" in label:
                continue
            raws = _stored_raws(platform, str(code), spec)
            listed = {cfg.get(source_id, {}).get(r) for r in raws}
            (seen if listed == {"assignment"} else missing).append((source_id, code))
    assert not missing
    for source_id in ("az.yuma.recorder_index", "id.ada.recorder_index",
                      "ny.orleans.recorder_index", "or.klamath.recorder_index",
                      "or.polk.recorder_index", "tx.ector.recorder_index"):  # fmt: skip
        assert any(s == source_id for s, _ in seen), source_id
    # Partial assignments stay out.
    assert "PARTIAL ASSIGNMENT OF JUDGMENT" not in cfg["tx.ector.recorder_index"]


def test_a_tyler_assignment_of_judgment_is_a_filing_of_the_abstract_it_cites() -> None:
    """Ector ASJ (stored as its description) citing an abstract: one assignment filing of the
    abstract; the abstract is a filing of itself."""
    cfg = judgment_filings.load()
    src = "tx.ector.recorder_index"
    rows = [
        _inst(f"{src}:1", "ABSTRACT OF JUDGMENT", source=src, county="48135"),
        _inst(
            f"{src}:2", "ASSIGNMENT OF JUDGMENT", source=src, county="48135", on=date(2026, 11, 20)
        ),
        _inst(f"{src}:3", "PARTIAL ASSIGNMENT OF JUDGMENT", source=src, county="48135"),
    ]
    refs = judgment_filings.cited(
        [
            {"from_uid": f"{src}:2", "to_uid": f"{src}:1", "ref_type": "assigns"},
            {"from_uid": f"{src}:3", "to_uid": f"{src}:1", "ref_type": "assigns"},
        ]
    )
    got = sorted((r["judgment_uid"], r["instrument_uid"], r["filing_kind"])
                 for r in judgment_filings.filings(rows, cfg, refs))  # fmt: skip
    assert got == [(f"{src}:1", f"{src}:1", "abstract"),
                   (f"{src}:1", f"{src}:2", "assignment")]  # fmt: skip


def test_a_helion_assignment_of_judgment_is_stored_by_name_and_listed() -> None:
    """Oregon Helion counties store the type's name (Polk ASJ: ASSIGNMENT OF JUDGEMENT)."""
    cfg = judgment_filings.load()
    src = "or.polk.recorder_index"
    rows = [_inst(f"{src}:2", "ASSIGNMENT OF JUDGEMENT", source=src, county="41053")]
    refs = judgment_filings.cited(
        [{"from_uid": f"{src}:2", "to_uid": f"{src}:1", "ref_type": "assigns"}]
    )
    got = [(r["judgment_uid"], r["filing_kind"])
           for r in judgment_filings.filings(rows, cfg, refs)]  # fmt: skip
    assert got == [(f"{src}:1", "assignment")]
    # Without the cited record there is no row: the document is not tied by its name.
    assert list(judgment_filings.filings(rows, cfg, {})) == []


def test_the_2026_12_22_states_list_only_the_documents_that_make_the_lien() -> None:
    cfg = judgment_filings.load()
    assert cfg["id.ada.recorder_index"]["ABSTRACT JUDGMENT"] == "abstract"
    assert cfg["ny.dutchess.clerk_index"]["TRANSCRIPT OF JUDGMENT"] == "transcript"
    assert cfg["nv.esmeralda.recorder_index"]["JUDGMENT"] == "certified_copy"
    assert cfg["or.malheur.recorder_index"]["CERTIFICATE OF EXTENSION OF JUDGMENT"] == "renewal"
    assert cfg["tn.shelby.recorder_index"]["COURT DECREE"] == "certified_copy"
    assert cfg["co.eagle.recorder_index"] == {"TRANSCRIPT OF JUDGMENT": "transcript"}
    assert cfg["nm.rio_arriba.recorder_index"] == {"TRANSCRIPT OF JUDGEMENT": "transcript"}
    assert cfg["ok.canadian.recorder_index"]["STATEMENT OF JUDGEMENT"] == "abstract"
    # California: the abstract is the lien (CCP 697.310); family-support abstracts stay out.
    assert not any("SUPP" in r and "NON SUPPORT" not in r for s, c in cfg.items()
                   if s.startswith("ca.") for r in c)  # fmt: skip
    # A plain Idaho JUDGMENT may quiet title; only the abstract is the lien (I.C. 10-1110).
    assert "JUDGMENT" not in cfg["id.blaine.recorder_index"]
    # Oregon's LIEN RECORD ABSTRACT also titles Department of Revenue tax liens.
    assert not any("LIEN RECORD ABSTRACT" in r for c in cfg.values() for r in c)
    # A WA or NC judgment is a lien from entry or docketing in court, not from a recording:
    # only assignments of a judgment (filings of the record they cite) are listed there.
    assert all(set(c.values()) == {"assignment"} for s, c in cfg.items()
               if s.startswith(("wa.", "nc.")))  # fmt: skip


@pytest.mark.parametrize(
    ("raw", "text", "label"),
    [
        ("JUDGMENT", "ABSTRACT OF JUDGMENT CASE NO. 20-M03C-00012", "state_money_judgment"),
        ("JUDGEMENT", "CASE # CC-03-2020-C-12", "state_money_judgment"),
        ("JUDGMENT", "CIVIL ACTION NO. 20-C-12 AMOUNT 1,200.00", "state_money_judgment"),
        ("JUDGMENT NO FEE", "ABSTRACT OF JUDGMENT CASE # 20-M03M-00012", "criminal_case_judgment"),
        ("JUDGMENT", "CASE # 20-M03F-00012", "criminal_case_judgment"),
        ("JUDGMENT", "CASE # 20-F-12", "criminal_case_judgment"),
        ("JUDGEMENT-PROSECUTING ATT", "", "criminal_case_judgment"),
        ("JUDGMENT", "2:20-CV-00012", "federal_money_judgment"),
        ("JUDGMENT LIEN", "ABSTRACT OF JUDGMENT", "judgment_lien"),
        ("JUDG/LN NC", None, "judgment_lien"),
        # The case number is more exact than the printed type.
        ("JUDGMENT LIEN", "CASE # 20-M03C-00012", "state_money_judgment"),
        ("JUDGEMENT STATE TAX", "", "tax_lien"),
        ("JUDGMENT", "NOTICE OF TAX LIEN", "tax_lien"),
        ("JUDGMENT", "NOTICE OF LIEN 1-2-20", "other_lien"),
        ("JUDGMENT", "ABSTRACT OF JUDGMENT CASE NO. M03M-12", "criminal_case_judgment"),
        ("JUDGMENT", "CIVIL ACTION NO 20C-12", "state_money_judgment"),
        # Nothing printed says which court or what kind: unclear, whoever the creditor is.
        ("JUDGMENT", "AMOUNT 1,200.00", "unclear"),
        ("JUDGMENT", None, "unclear"),
        ("JUDGMENT", "CIVIL ABSTRACT OF JUDGMENT", "unclear"),
        ("JUDGMENT", "CASE # 20-M03W-00012", "unclear"),
        ("JUDGMENT", "DEED BOOK 20 PAGE 12", "unclear"),
        # Family court entries give no filing.
        ("JUDGMENT", "CASE NO. FC-03-2020-D-9", None),
        ("JUDGMENT", "CIVIL ACTION NO. 20-D-9", None),
        ("JUDGMENT", "ABSTRACT CA#20D-9", None),
        ("JUDGEMENT", "CHILD SUPPORT ORDER", None),
        # A release filed among the judgments is not one.
        ("JUDGMENT", "RELEASE OF LIEN 1-2-20", None),
    ],
)
def test_a_west_virginia_judgment_is_labelled_by_what_its_entry_prints(
    raw: str, text: str | None, label: str | None
) -> None:
    row = {**_inst("w1", raw, source="wv.boone.recorder_index"), "legal_desc_raw": text}
    cfg = {"wv.boone.recorder_index": {raw: "docketed"}}
    assert [r["judgment_class"] for r in judgment_filings.filings([row], cfg)] == (
        [label] if label else []
    )


@pytest.mark.parametrize(
    ("source", "text", "label"),
    [
        ("fl.walton", "CERT COPY: JUDGMENT: FINES & COSTS", None),
        ("fl.walton", "FINAL JUDGMENT OF DISSOLUTION", None),
        ("fl.walton", "CERT COPY: JUDGMENT PROBATION FEES", "criminal_case_judgment"),
        ("fl.walton", "CERT. COPY: CIVIL JUDGMENT FOR RESTITUTION", "criminal_case_judgment"),
        ("fl.walton", "DEFAULT FINAL JUDGMENT", "unclear"),
        ("fl.gadsden", "20-CF-12 CIRCUIT COURT", "criminal_case_judgment"),
        ("fl.gadsden", "20-CC-12 COUNTY COURT", "unclear"),
    ],
)
def test_florida_fines_and_family_papers_are_not_money_judgments(
    source: str, text: str, label: str | None
) -> None:
    sid = f"{source}.recorder_index"
    row = {**_inst("f1", "JUDGMENT", source=sid), "legal_desc_raw": text}
    got = [r["judgment_class"] for r in judgment_filings.filings([row], judgment_filings.load())]
    assert got == ([label] if label else [])


def test_a_source_without_a_rule_set_has_no_class() -> None:
    row = {**_inst("w1", "A/J"), "legal_desc_raw": "20-M03C-00012"}
    assert [r["judgment_class"] for r in judgment_filings.filings([row], CFG)] == [None]


def test_the_shipped_class_rules_name_known_classes() -> None:
    classes = {*VOCABULARIES[("judgment_lien_filing", "judgment_class")], judgment_filings.DROP}
    sets = judgment_filings.load_classes()
    assert {r.outcome for rules in sets.values() for r in rules} <= classes
    with pytest.raises(ValueError, match="bad rule"):
        judgment_filings.parse_classes(
            {"rule_sets": {"zz.": [{"class": "good", "in": "text", "pattern": "x"}]}})  # fmt: skip


def test_every_loaded_west_virginia_clerk_lists_its_judgments() -> None:
    cfg = judgment_filings.load()
    wv = {p.stem for p in (CONFIG_DIR / "recorders").rglob("wv.*.recorder_index.yaml")}
    listed = {s for s in cfg if s.startswith("wv.")}
    assert listed <= wv
    assert all(set(cfg[s].values()) == {"docketed"} for s in listed)
    assert not any("ASSIGN" in raw or "AFF" in raw for s in listed for raw in cfg[s])
