"""Discovery of new sale and debt layers (equity.discovery), against fake catalogs."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from equity import discovery

NOW = datetime(2026, 11, 23, tzinfo=UTC)


@dataclass
class _Resp:
    content: bytes


class FakeClient:
    def __init__(self, arcgis: list[dict[str, Any]], socrata: list[dict[str, Any]]) -> None:
        self.arcgis, self.socrata = arcgis, socrata
        self.data_gov: list[dict[str, Any]] = []
        self.map: dict[str, str] = {}  # "lon,lat" -> county FIPS
        self.layers: dict[str, dict[str, Any]] = {}  # service or layer URL -> its JSON

    def get(self, url: str, params: dict[str, str] | None = None) -> _Resp:
        if url == discovery.DATA_GOV:
            return _Resp(json.dumps({"results": self.data_gov}).encode())
        if url == discovery.COUNTY_MAP:
            assert params is not None
            geoid = self.map.get(params["geometry"])
            rows = [{"attributes": {"GEOID": geoid}}] if geoid else []
            return _Resp(json.dumps({"features": rows}).encode())
        if "/rest/services/" in url:
            if url not in self.layers:
                raise OSError("refused")
            return _Resp(json.dumps(self.layers[url]).encode())
        if url == discovery.ARCGIS:
            return _Resp(json.dumps({"results": self.arcgis}).encode())
        return _Resp(json.dumps({"results": self.socrata}).encode())


def _cfg(tmp_path: Path) -> Path:
    cfg = tmp_path / "cfg"
    (cfg / "liens").mkdir(parents=True)
    (cfg / "discovery.yaml").write_text(
        "terms: [tax sale]\nmax_age_days: 365\nper_term: 10\nexclude_title_words: [test]\n"
    )
    (cfg / "liens" / "known.yaml").write_text(
        "layer_url: https://services1.arcgis.com/abc/arcgis/rest/services/Known_Tax_Sale/"
        "FeatureServer/0\ndataset: abcd-1234\n")  # fmt: skip
    return cfg


def _ag(title: str, url: str, days_old: int) -> dict[str, Any]:
    ms = int((NOW.timestamp() - days_old * 86400) * 1000)
    return {"id": title[:4], "title": title, "owner": "o", "url": url, "modified": ms}


def test_new_candidates_skip_known_old_and_off_topic_layers(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    base = "https://services1.arcgis.com/abc/arcgis/rest/services/"
    client = FakeClient(
        [_ag("2026 Tax Sale", base + "County_2026/FeatureServer", 10),
         _ag("Known Tax Sale", base + "Known_Tax_Sale/FeatureServer", 5),     # configured
         _ag("Old Tax Sale", base + "Old/FeatureServer", 900),                # stale
         _ag("Tax Sale test copy", base + "T/FeatureServer", 3),              # excluded word
         _ag("Parcels", base + "P/FeatureServer", 3)],                        # term not in title
        [{"resource": {"id": "abcd-1234", "name": "Tax Sale List", "data_updated_at": "2026-11-01"},
          "metadata": {"domain": "data.x.gov"}},                              # configured
         {"resource": {"id": "wxyz-9876", "name": "Annual Tax Sale",
                       "data_updated_at": "2026-10-01"},
          "metadata": {"domain": "data.y.gov"}}],
    )  # fmt: skip
    out = tmp_path / "out"
    first = discovery.run(out, client, NOW, cfg, [])  # type: ignore[arg-type]
    assert first["candidates"] == 2 and first["compared_with"] is None
    assert [c["title"] for c in first["new"]] == ["2026 Tax Sale", "Annual Tax Sale"]
    later = datetime(2026, 11, 30, tzinfo=UTC)
    client.arcgis.append(_ag("Spring Tax Sale", base + "Spring/FeatureServer", 1))
    second = discovery.run(out, client, later, cfg, [])  # type: ignore[arg-type]
    assert second["compared_with"] == "2026-11-23"
    assert [c["title"] for c in second["new"]] == ["Spring Tax Sale"]
    text = discovery.markdown(second)
    assert "New candidate layers since 2026-11-23 (1 of 3)" in text and "Spring Tax Sale" in text


def test_known_urls_normalize_layer_and_service_forms(tmp_path: Path) -> None:
    known = discovery.known_urls(_cfg(tmp_path))
    assert "services1.arcgis.com/abc/arcgis/rest/services/known_tax_sale/featureserver" in known
    assert "socrata:abcd-1234" in known
    assert discovery.normalize("https://h/x/MapServer/3?f=json") == "h/x/mapserver"
    assert discovery.known_urls()  # the repo's own configs


TYPES = """
record_types:
  owner:
    group: parcels
    terms: [parcel owner]
    columns: {owner: '^OWNER', parcel: 'PIN'}
  deed:
    group: sales
    terms: [deed]
    columns: {party: 'GRANTOR', event: 'BOOK'}
max_age_days: 365
per_term: 10
probe_top: 5
exclude_title_phrases: [deed restriction]
"""


@dataclass(frozen=True)
class _Cover:
    group: str
    scope: str
    state: str
    fips: str


def _typed(tmp_path: Path) -> Path:
    cfg = tmp_path / "typed"
    cfg.mkdir()
    (cfg / "discovery.yaml").write_text(TYPES)
    return cfg


def test_candidates_rank_by_the_gap_they_fill_and_are_told_by_their_columns(tmp_path: Path) -> None:
    base = "https://h.gov/arcgis/rest/services/"
    has = _ag("Parcel Owner, Adams County, Pennsylvania", base + "A/FeatureServer", 1)
    lacks = _ag("Parcel Owner, Cambria County, PA", base + "B/FeatureServer", 9)
    mapped = _ag("Parcel Owner", base + "C/FeatureServer", 5)
    mapped["extent"] = [[-79.1, 40.2], [-78.3, 40.8]]
    abroad = _ag("Parcel Owner", base + "D/FeatureServer", 5)
    abroad["extent"] = [[-80.0, 43.0], [-79.0, 44.0]]
    nowhere = _ag("Parcel Owner", base + "E/FeatureServer", 2)
    nowhere["extent"] = [[-180, -90], [180, 90]]
    client = FakeClient([has, lacks, mapped, abroad, nowhere], [])
    client.map = {"-78.7,40.5": "42021"}
    client.layers = {
        base + "B/FeatureServer": {"layers": [{"id": 8}], "tables": []},
        base + "B/FeatureServer/8": {"fields": [{"name": "Owner_1"}, {"name": "PIN"}]},
        base + "C/FeatureServer": {"layers": [{"id": 0}]},
        base + "C/FeatureServer/0": {"fields": [{"name": "PIN"}]},
    }
    cover = [_Cover("parcels", "county", "PA", "42001")]
    got = discovery.run(tmp_path / "o", client, NOW, _typed(tmp_path), cover)  # type: ignore[arg-type]
    assert [(c["url"][-15], c["place"], c["gap"], c["confirmed"]) for c in got["new"]] == [
        ("C", "42021", 3, []),         # placed by its extent; read, no owner column
        ("B", "42021", 3, ["owner"]),  # placed by its words
        ("E", "", 1, None),            # a world-wide extent places nothing; refused: not read
        ("A", "42001", 0, None),       # the county already has an owner list
    ]  # fmt: skip
    assert got["abroad"] == 1
    text = discovery.markdown(got)
    assert "| county has none | 42021 | owner | nothing |" in text and "1 left out" in text


def test_a_statewide_source_fills_every_county() -> None:
    have, full = discovery.filled([_Cover("parcels", "state", "OH", "39"),
                                   _Cover("sales", "county", "OH", "39051")])  # fmt: skip
    assert discovery.gap("parcels", "OH", "39051", have, full) == 0
    assert discovery.gap("sales", "OH", "39051", have, full) == 0
    assert discovery.gap("sales", "OH", "39001", have, full) == 3
    assert discovery.gap("sales", "OH", "", have, full) == 2
    assert discovery.gap("court", "", "", have, full) == 1


def test_data_gov_is_searched_and_one_catalog_down_keeps_the_others(tmp_path: Path) -> None:
    client = FakeClient([], [])
    client.data_gov = [
        {"dcat": {"title": "Recorded Deeds", "identifier": "x", "modified": "2026-10-01T00:00Z",
                  "keyword": ["Lake County Illinois"], "publisher": {"name": "Lake County GIS"},
                  "distribution": [{"accessURL": "https://h.gov/a/rest/services/D/MapServer/3"}]}},
        {"dcat": {"title": "Deed Restriction List", "identifier": "y", "modified": "2026-10-01",
                  "landingPage": "https://h.gov/y"}},
    ]  # fmt: skip
    client.arcgis = None  # type: ignore[assignment]
    got = discovery.run(tmp_path / "o", client, NOW, _typed(tmp_path), [])  # type: ignore[arg-type]
    assert [(c["title"], c["place"], c["catalog"]) for c in got["new"]] == [
        ("Recorded Deeds", "17097", "data.gov")]  # fmt: skip
    assert {f.split()[0] for f in got["failed"]} == {"arcgis"}  # {"results": null} is no answer


def test_a_catalog_that_fails_is_named(tmp_path: Path) -> None:
    class Down(FakeClient):
        def get(self, url: str, params: dict[str, str] | None = None) -> _Resp:
            if url == discovery.SOCRATA:
                raise OSError("down")
            return super().get(url, params)

    client = Down([_ag("Deed index", "https://h.gov/x/FeatureServer", 3)], [])
    got = discovery.run(tmp_path / "o", client, NOW, _typed(tmp_path), [])  # type: ignore[arg-type]
    assert len(got["new"]) == 1 and len(got["failed"]) == 2
    assert "Not searched: socrata 'deed': OSError" in discovery.markdown(got)


def test_place_needs_one_state_and_one_county() -> None:
    assert discovery.place("Owner names | Grant County | WA") == ("WA", "53025")
    assert discovery.place(discovery._words("Owners", "Admin_GrantCoWA")) == ("WA", "53025")
    assert discovery.place("Kanawha County West Virginia parcels") == ("WV", "54039")
    assert discovery.place("Grant County parcels") == ("", "")  # which of the 14
    assert discovery.place("Ohio and Indiana parcels") == ("", "")
    assert discovery.place("Adams County and Berks County, Pennsylvania") == ("PA", "")


def test_the_committed_types_are_told_apart_by_real_field_names() -> None:
    types = discovery.record_types(discovery._load("discovery.yaml"))
    assert discovery.types_of(["MAP_NUMBER", "OWNER_NAME_1", "DEED_BOOK"], types) == ["owner"]
    assert discovery.types_of(["PIN", "NAMOWN"], types) == ["owner"]
    assert discovery.types_of(["PARCELID", "STATEDAREA", "Shape__Area"], types) == []
    assert discovery.types_of(["GRANTOR", "GRANTEE", "BOOK", "PAGE"], types) == ["deed"]
    assert discovery.types_of(["MORTGAGEE", "REC_DATE"], types) == ["mortgage"]
    assert discovery.types_of(["Plaintiff", "CaseNo"], types) == ["judgment"]
    assert {"owner", "deed", "mortgage", "lien", "judgment", "release"} <= set(types)


def test_underscores_in_a_title_are_spaces() -> None:
    row = {"catalog": "arcgis", "url": "https://h/x/FeatureServer", "modified": "2026-11-01"}
    found = [{**row, "title": "Old_Deed_Index_2025", "term": "deed"},
             {**row, "url": "https://h/y/FeatureServer", "title": "Deed_Restrictions_WFL1",
              "term": "deed"}]  # fmt: skip
    got = discovery.candidates(found, set(), NOW, 365, ["deed restrictions"])
    assert [c["title"] for c in got] == ["Old_Deed_Index_2025"]


def _weekly(tmp_path: Path, second: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Two weeks with one deed index: `second` stands in for ArcGIS Online in week two, and all
    is well again in week three."""
    out, cfg = tmp_path / "o", _typed(tmp_path)
    layer = [_ag("Deed index", "https://h.gov/x/FeatureServer", 3)]
    row = {"resource": {"id": "abcd-1234", "name": "Deed list", "updatedAt": "2026-11-01"},
           "metadata": {"domain": "data.x.gov"}}  # fmt: skip
    discovery.run(out, FakeClient(layer, [row]), NOW, cfg, [])  # type: ignore[arg-type]

    class Odd(FakeClient):
        def get(self, url: str, params: dict[str, str] | None = None) -> _Resp:
            if url == discovery.ARCGIS:
                return _Resp(json.dumps(second).encode())
            return super().get(url, params)

    week2 = discovery.run(out, Odd([], [row]), datetime(2026, 11, 30, tzinfo=UTC), cfg, [])  # type: ignore[arg-type]
    week3 = discovery.run(out, FakeClient(layer, [row]), datetime(2026, 12, 7, tzinfo=UTC), cfg, [])  # type: ignore[arg-type]
    return week2, week3


@pytest.mark.parametrize("answer", [{"error": {"code": 500, "message": "x"}}, {}, [],
                                    {"results": []}])  # fmt: skip
def test_a_catalogs_bad_week_does_not_erase_its_history(tmp_path: Path, answer: Any) -> None:
    week2, week3 = _weekly(tmp_path, answer)
    assert any(f.startswith("arcgis") for f in week2["failed"])
    assert week2["new"] == [] and week3["new"] == [] and week3["failed"] == []


def test_a_layer_really_taken_down_leaves_the_history(tmp_path: Path) -> None:
    other = {"results": [_ag("Deed book", "https://h.gov/y/FeatureServer", 3)]}
    week2, week3 = _weekly(tmp_path, other)
    assert week2["failed"] == [] and [c["title"] for c in week2["new"]] == ["Deed book"]
    assert [c["title"] for c in week3["new"]] == ["Deed index"]


def test_when_no_catalog_answers_the_run_fails_and_writes_nothing(tmp_path: Path) -> None:
    class Down(FakeClient):
        def get(self, url: str, params: dict[str, str] | None = None) -> _Resp:
            return _Resp(b'{"error": {"code": 503}}')

    with pytest.raises(RuntimeError, match="no catalog could be searched"):
        discovery.run(tmp_path / "o", Down([], []), NOW, _typed(tmp_path), [])  # type: ignore[arg-type]
    assert not list(tmp_path.glob("o/*.json"))


def test_the_weekly_job_opens_an_issue_exactly_when_there_is_something_new(tmp_path: Path) -> None:
    job = (Path(__file__).parents[1] / ".github" / "workflows" / "discovery.yml").read_text()
    (pattern,) = re.findall(r"grep -Eq '([^']+)' found\.md", job)
    client = FakeClient([_ag("Deed index", "https://h.gov/x/FeatureServer", 3)], [])
    cfg = _typed(tmp_path)
    first = discovery.run(tmp_path / "o", client, NOW, cfg, [])  # type: ignore[arg-type]
    again = discovery.run(tmp_path / "o", client, datetime(2026, 11, 30, tzinfo=UTC), cfg, [])  # type: ignore[arg-type]
    assert re.search(pattern, discovery.markdown(first), re.M)
    assert again["new"] == [] and not re.search(pattern, discovery.markdown(again), re.M)
