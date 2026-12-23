"""End-to-end scenarios: each file in scenarios/ is a tiny synthetic world and the answers the
whole pipeline must give on it (see world.py for the format). One file per rule or edge, so a
change that breaks a rule fails by name. These are the public, pseudonymized half of the
golden set; real cases verified by hand live in config/private/golden_search/ (git-ignored)
and are promoted here as pseudonymized scenarios (equity.golden promote)."""

from __future__ import annotations

import copy
import re
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity import court_land, facts, forensic, search, title_report, watch
from equity.rules import searches
from equity.search_index import (
    FileSource,
    build,
    compact,
    connect,
    index_matcher,
    index_supplements,
)
from tests.e2e.world import write_derived, write_sources

SCENARIOS = sorted((Path(__file__).parent / "scenarios").glob("*.yaml"))
AS_OF = date(2026, 11, 27)  # fixed, so ages and years left do not drift


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text())
    assert data["name"] == path.stem, f"{path.name}: name must match the file name"
    assert data.get("doc"), f"{path.name}: say in doc what rule the scenario pins"
    return data


def _config(tmp: Path, cfg: dict[str, Any]) -> Path:
    """Owner config for this scenario only (defaults: every owner decision unset)."""
    d = tmp / "config"
    d.mkdir()
    rules = cfg.get("rules", {"transfer_flags": {"nominal_consideration_max": None}})
    (d / "rules.yaml").write_text(yaml.safe_dump(rules))
    (d / "sol.yaml").write_text(yaml.safe_dump({"states": cfg.get("sol", {})}))
    return d


def _same(got: Any, want: Any) -> bool:
    if isinstance(want, dict) and isinstance(got, dict):
        return set(got) == set(want) and all(_same(got[k], want[k]) for k in want)
    if isinstance(want, float) or isinstance(got, float):
        return got is not None and want is not None and abs(float(got) - float(want)) < 0.01
    if isinstance(got, date):
        return str(got) == str(want)
    if isinstance(want, list) and isinstance(got, list):
        return len(got) == len(want) and all(_same(g, w) for g, w in zip(got, want, strict=True))
    if hasattr(got, "__float__") and isinstance(want, int) and not isinstance(got, bool):
        return float(got) == float(want)
    return bool(got == want)


def _step(got: Any, part: str) -> Any:
    """One part of a dotted path: a dict key, or a list index (0, 1, ...)."""
    if isinstance(got, dict):
        return got.get(part)
    if isinstance(got, list) and part.isdigit():
        return got[int(part)] if int(part) < len(got) else None
    return None


def _check_fields(where: str, got: dict[str, Any], want: dict[str, Any]) -> list[str]:
    return [f"{where}.{k}: got {got.get(k)!r}, want {v!r}" for k, v in want.items()
            if not _same(got.get(k), v)]  # fmt: skip


def _walk(got: Any, path: str) -> Any:
    """A dotted path into nested dicts and lists (a list index is a number)."""
    for part in path.split("."):
        if isinstance(got, dict):
            got = got.get(part)
        elif isinstance(got, list) and part.isdigit() and int(part) < len(got):
            got = got[int(part)]
        else:
            return None
    return got


RULES = {"court_land": lambda lake: court_land.run(lake, log=lambda _m: None, computed_on=AS_OF)}


def _rules(lake: Path, names: list[str]) -> None:
    """Lake rules a scenario asks for (its `rules`), run on its lake before indexing."""
    for name in names:
        RULES[name](lake)


def _index(lake: Path, db: Path) -> duckdb.DuckDBPyConnection:
    con = connect(db)
    src = FileSource(lake)
    build(con, src, workers=1, log=lambda _m: None)
    index_matcher(con, src, log=lambda _m: None)
    index_supplements(con, src, log=lambda _m: None)
    compact(con)
    return con


def check(con: duckdb.DuckDBPyConnection, e: dict[str, Any], cfg: Path,
          baselines: dict[int, Path], i: int) -> list[str]:  # fmt: skip
    """The failures of one expectation (empty when it holds)."""
    got: Any
    rows: Any
    kind, x = next(iter(e.items()))
    if kind == "search":
        hits = search.search(con, x["query"], x.get("state"), x.get("kind"), x.get("limit", 25))
        refs = [h.ref for h in hits]
        out = []
        if "top" in x and (not refs or refs[0] != x["top"]):
            out.append(f"search {x['query']!r}: top {refs[:1]}, want {x['top']}")
        if "rule" in x and (not hits or hits[0].rule != x["rule"]):
            out.append(f"search {x['query']!r}: rule {hits[0].rule if hits else None}, "
                       f"want {x['rule']}")  # fmt: skip
        out += [f"search {x['query']!r}: missing {r}" for r in x.get("includes", [])
                if r not in refs]  # fmt: skip
        out += [f"search {x['query']!r}: must not return {r}" for r in x.get("excludes", [])
                if r in refs]  # fmt: skip
        if "count" in x and len(hits) != x["count"]:
            out.append(f"search {x['query']!r}: {len(hits)} hits, want {x['count']}")
        for ref, want in x.get("hits", {}).items():  # fields of one hit, by ref
            hit = next((asdict(h) for h in hits if h.ref == ref), None)
            out += ([f"search {x['query']!r}: no hit {ref}"] if hit is None
                    else _check_fields(f"hit {ref}", hit, want))  # fmt: skip
        return out
    if kind == "grade":
        g = search.grade_pair(con, x["debtor"], x["owner"])
        return _check_fields("grade", g, {"grade": x["grade"], "rule": x["rule"]})
    if kind == "lead":
        rows = search._rows(con, "SELECT * FROM leads WHERE name_key = name_key(?) AND state = ?",
                            [x["name"], x["state"]])  # fmt: skip
        if x.get("absent"):
            return [f"lead {x['name']}: present, want absent"] if rows else []
        if len(rows) != 1:
            return [f"lead {x['name']} {x['state']}: {len(rows)} rows, want 1"]
        return _check_fields(f"lead {x['name']}", rows[0], x.get("fields", {}))
    if kind == "stack":  # with as_of: the stack on that date (recording dates)
        on = date.fromisoformat(str(x["as_of"])) if x.get("as_of") else None
        s = forensic.priority_stack(con, x["parcel"], x.get("lien"), on)
        out = []
        if "order" in x:
            order = [d["instrument_uid"] for d in s["encumbrances"]]
            if order != x["order"]:
                out.append(f"stack {x['parcel']}: order {order}, want {x['order']}")
        if "released" in x:
            rel = sorted(d["instrument_uid"] for d in s["encumbrances"] if d["released"])
            if rel != sorted(x["released"]):
                out.append(f"stack {x['parcel']}: released {rel}, want {x['released']}")
        for path, want in x.get("fields", {}).items():  # the whole stack, by dotted path
            got = _walk(s, path)
            if not _same(got, want):
                out.append(f"stack {x['parcel']}.{path}: got {got!r}, want {want!r}")
        return out + _check_fields("stack.position", s.get("position") or {},
                                   x.get("position", {}))  # fmt: skip
    if kind == "badges":
        b = forensic.transfer_badges(con, x["debtor"], config_dir=cfg)
        deeds = {d["deed"].split(":", 1)[1]: d for d in b["deeds"]}
        out = []
        if "deeds" in x and sorted(deeds) != sorted(x["deeds"]):
            out.append(f"badges: deeds {sorted(deeds)}, want {sorted(x['deeds'])}")
        for uid, want in x.get("on", {}).items():
            got = set(deeds.get(uid, {}).get("badges", []))
            out += [f"badges {uid}: missing {m}" for m in want.get("has", []) if m not in got]
            out += [f"badges {uid}: must not have {m}" for m in want.get("lacks", [])
                    if m in got]  # fmt: skip
            if "facts" in want:  # the derived facts (docs/definitions.md), exactly
                facts_got = deeds.get(uid, {}).get("facts", {})
                out += _check_fields(f"badges {uid}.facts", facts_got, want["facts"])
        return out
    if kind == "ring":
        r = forensic.entity_ring(con, x["debtor"])
        firms = {f["name"]: f for f in r["businesses"]}
        if "businesses" in x and sorted(firms) != sorted(x["businesses"]):
            return [f"ring: businesses {sorted(firms)}, want {sorted(x['businesses'])}"]
        out = []
        for name, want in x.get("on", {}).items():
            f = firms.get(name)
            if f is None:
                out.append(f"ring: no business {name}")
                continue
            if "parcels" in want:
                got = sorted(p["parcel_uid"] for p in f["parcels"])
                if got != sorted(want.pop("parcels")):
                    out.append(f"ring {name}: parcels {got}")
            if "deeds_from_debtor" in want:
                got = sorted(d["deed"].split(":", 1)[1] for d in f["deeds_from_debtor"])
                if got != sorted(want.pop("deeds_from_debtor")):
                    out.append(f"ring {name}: deeds {got}")
            out += _check_fields(f"ring {name}", f, want)
        return out
    if kind == "facts":
        rows = con.execute("SELECT lead_id FROM leads WHERE name_key = name_key(?) AND state = ?",
                           [x["name"], x["state"]]).fetchall()  # fmt: skip
        if len(rows) != 1:
            return [f"facts {x['name']}: {len(rows)} leads"]
        sheet = facts.fact_sheet(con, int(rows[0][0]), config_dir=cfg, as_of=AS_OF)
        assert sheet is not None
        out = _check_fields("facts.factors", sheet["factors"], x.get("factors", {}))
        out += [f"facts: no gap containing {g!r}" for g in x.get("gaps_include", [])
                if not any(g in s for s in sheet["gaps"])]  # fmt: skip
        out += [f"facts: unexpected gap containing {g!r}" for g in x.get("gaps_exclude", [])
                if any(g in s for s in sheet["gaps"])]  # fmt: skip
        if "held_as_creditor" in x:  # [kind, ref, role, record_uid, amount], in order
            got = [[h["kind"], h["ref"], h["role"], h["record_uid"], h["amount"]]
                   for h in sheet["held_as_creditor"]]  # fmt: skip
            if not _same(got, x["held_as_creditor"]):
                out.append(f"facts.held_as_creditor: {got}, want {x['held_as_creditor']}")
        for path, want in x.get("fields", {}).items():  # the sheet, by dotted path
            got = _walk(sheet, path)
            if not _same(got, want):
                out.append(f"facts.{path}: got {got!r}, want {want!r}")
        if "bankruptcy_facts" in x:  # [fact, subject_id, related_id], in order
            got = [[f["fact"], f["subject_id"], f["related_id"]]
                   for f in sheet["bankruptcy_facts"]]  # fmt: skip
            if got != x["bankruptcy_facts"]:
                out.append(f"facts.bankruptcy_facts: {got}, want {x['bankruptcy_facts']}")
        return out
    if kind == "saved_search":  # a config/searches file over the scenario's derived run
        return _check_saved_search(x, cfg.parent / "derived", con)
    if kind == "parcel":
        recs = search.show_parcel(con, x["parcel"])
        if not recs:
            return [f"parcel {x['parcel']}: not found"]
        out = []
        for path, want in x.get("fields", {}).items():
            got = recs[0]
            got = _walk(got, path)
            if not _same(got, want):
                out.append(f"parcel {x['parcel']}.{path}: got {got!r}, want {want!r}")
        return out
    if kind == "show":  # one party's record (search --show), fields by dotted path
        e = search.show(con, x["ref"])
        if e is None:
            return [f"show {x['ref']}: not found"]
        out = []
        for path, want in x.get("fields", {}).items():
            got: Any = asdict(e)
            for part in path.split("."):
                got = _step(got, part)
            if not _same(got, want):
                out.append(f"show {x['ref']}.{path}: got {got!r}, want {want!r}")
        return out
    if kind == "chain":  # the deed chain (equity.chain_of_title) through --parcel and the report
        return _check_chain(con, x)
    if kind == "name_flag":
        got = con.execute("SELECT name_flag(?)", [x["raw_name"]]).fetchone()
        return [] if got and got[0] == x["flag"] else [f"name_flag {x['raw_name']!r}: {got}"]
    if kind == "watch":
        results = watch.check(con, x["entries"], baselines[i])
        out = []
        for r, want in zip(results, x.get("new", []), strict=False):
            got = r["new"]
            if sorted(got) != sorted(want):
                out.append(f"watch {r['key']}: new {got}, want {want}")
        return out
    if kind == "household":
        h = forensic.household(con, x["debtor"])
        links = {(lk["link"], lk.get("parcel_uid") or lk.get("ref")) for lk in h["leads"]}
        out = [f"household: missing {tuple(w)}" for w in x.get("includes", [])
               if tuple(w) not in links]  # fmt: skip
        out += [f"household: must not have {tuple(w)}" for w in x.get("excludes", [])
                if tuple(w) in links]  # fmt: skip
        return out
    if kind == "portfolios":
        rows = forensic.creditor_portfolios(con, x["state"], x.get("min_leads", 1))
        got = [(r["creditor"], int(r["leads"])) for r in rows]
        want = [tuple(w) for w in x["creditors"]]
        return [] if got == want else [f"portfolios: {got}, want {want}"]
    if kind == "network":  # edges [from, to, kind] the walk must and must not have
        g = search.network(con, x["ref"], x.get("hops", 2))
        have = {(e["from"], e["to"], e["kind"]) for e in g["edges"]}
        out = [f"network: missing edge {tuple(w)}" for w in x.get("edges_include", [])
               if tuple(w) not in have]  # fmt: skip
        out += [f"network: must not have edge {tuple(w)}" for w in x.get("edges_exclude", [])
                if tuple(w) in have]  # fmt: skip
        return out
    if kind == "rights_map":  # forensic.rights_map on a petition date, by dotted path
        m = forensic.rights_map(con, x["debtor"], date.fromisoformat(str(x["as_of_petition"])))
        out = []
        for path, want in x.get("fields", {}).items():
            got = _walk(m, path)
            if not _same(got, want):
                out.append(f"rights_map.{path}: got {got!r}, want {want!r}")
        return out
    if kind == "timeline":
        kinds = [ev["kind"] for ev in forensic.timeline(con, x["debtor"])["events"]]
        it = iter(kinds)
        if not all(k in it for k in x["in_order"]):
            return [f"timeline: {kinds} lacks the order {x['in_order']}"]
        return []
    raise AssertionError(f"unknown expectation {kind}")


def _check_saved_search(x: dict[str, Any], derived: Path,
                        con: duckdb.DuckDBPyConnection) -> list[str]:  # fmt: skip
    """Run one saved search (its file's params, with the scenario's on top) on the run
    `x['run']` (or, for an `over: index` search, on the scenario's search index) and compare
    the `key` column of its rows, in order, and fields of some rows."""
    name, key = x["name"], x.get("key", "claim_uid")
    spec = searches.load(searches.SEARCH_DIR / f"{name}.yaml")
    if searches.over(spec) == "index":
        out_dir = derived.parent / "index_searches"
        res = searches.run_index_search(spec, con, out_dir, x.get("params", {}))
        path = out_dir / f"{name}.parquet"
    else:
        spec["params"] = {**spec["params"], **x.get("params", {})}
        res = searches.run_search(spec, x["run"], derived)
        path = derived / x["run"].lower() / "searches" / f"{name}.parquet"
    if "skipped" in res:
        return [f"saved search {name}: skipped ({res['skipped']})"]
    c = duckdb.connect()
    cur = c.execute("SELECT * FROM read_parquet(?)", [path.as_posix()])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    c.close()
    got = [r[key] for r in rows]
    out = [] if got == x["rows"] else [f"saved search {name}: rows {got}, want {x['rows']}"]
    by_key = {r[key]: r for r in rows}
    for k, want in x.get("on", {}).items():
        out += ([f"saved search {name}: no row {k}"] if k not in by_key
                else _check_fields(f"saved search {name} {k}", by_key[k], want))  # fmt: skip
    return out


def _check_chain(con: duckdb.DuckDBPyConnection, x: dict[str, Any]) -> list[str]:
    parcel = x["parcel"]
    recs = search.show_parcel(con, parcel)
    if not recs:
        return [f"chain {parcel}: not found"]
    chain = recs[0]["chain"]
    out = [] if chain["available"] else [f"chain {parcel}: no chain in the index"]
    for on, want in x.get("owners_on", {}).items():
        past = search.show_parcel(con, parcel, date.fromisoformat(on))[0]["as_of"]
        got = sorted(o["ref"] for o in past.get("chain_owners", []))
        if got != sorted(want):
            out.append(f"chain {parcel} owners on {on}: {got}, want {sorted(want)}")
    if "sole_owner_windows" in x:
        got = [[w["ref"], str(w["valid_from"]), str(w["valid_to"])]
               for w in chain["sole_owner_windows"]]  # fmt: skip
        if got != x["sole_owner_windows"]:
            out.append(f"chain {parcel} sole owners: {got}")
    by_deed = {p["opened_by"].split(":", 1)[1]: p for p in chain["periods"]}
    for uid, want in x.get("subtypes", {}).items():
        got = by_deed.get(uid, {}).get("deed_subtype")
        if got != want:
            out.append(f"chain {parcel} subtype of {uid}: {got!r}, want {want!r}")
    by_party = {p["ref"].split(":", 1)[1]: p for p in chain["periods"]}
    for pid, want in x.get("tenancy", {}).items():
        got = by_party.get(pid, {}).get("tenancy")
        if got != want:
            out.append(f"chain {parcel} tenancy of {pid}: {got!r}, want {want!r}")
    facts = {(f["fact"], f["subject_id"]): next((f[k] for k in ("value_bool", "value_num",
             "value_text") if f[k] is not None), None) for f in chain["facts"]}  # fmt: skip
    for fact, subjects in x.get("facts", {}).items():
        for subject, want in subjects.items():
            got = facts.get((fact, subject))
            if not _same(got, want):
                out.append(f"chain {parcel} {fact} of {subject}: {got!r}, want {want!r}")
        extra = sorted(s for f, s in facts if f == fact and s not in subjects)
        if extra:
            out.append(f"chain {parcel} {fact}: unexpected rows for {extra}")
    if "vesting_at" in x:
        r = title_report.report(con, parcel)
        assert r is not None
        assert "Vested in (deed chain)" in title_report.markdown(r)
        at = {e["instrument_uid"]: sorted(h["ref"] for h in e["vesting_at_recording"] or [])
              for e in r["encumbrances"]}  # fmt: skip
        for uid, want in x["vesting_at"].items():
            if at.get(uid) != sorted(want):
                out.append(f"chain {parcel} vesting at {uid}: {at.get(uid)}, want {want}")
    return out


@pytest.mark.parametrize("path", SCENARIOS, ids=[p.stem for p in SCENARIOS])
def test_scenario(path: Path, tmp_path: Path) -> None:
    sc = _load(path)
    lake, db = tmp_path / "lake", tmp_path / "index.duckdb"
    write_sources(lake, sc["sources"])
    write_derived(lake, sc.get("derived", {}))
    _rules(lake, sc.get("rules", []))
    cfg = _config(tmp_path, sc.get("config", {}))
    con = _index(lake, db)
    baselines: dict[int, Path] = {}
    for i, e in enumerate(sc["expect"]):
        if "watch" in e:  # first look, before the scenario's later rows arrive
            baselines[i] = tmp_path / f"watch-{i}.json"
            watch.check(con, e["watch"]["entries"], baselines[i])
    if sc.get("then"):
        con.close()
        write_sources(lake, sc["then"])
        _rules(lake, sc.get("rules", []))
        con = _index(lake, db)
    failures = [f for i, e in enumerate(sc["expect"]) for f in check(con, e, cfg, baselines, i)]
    con.close()
    assert failures == [], f"{path.name}: {sc['doc']}\n  " + "\n  ".join(failures)


def test_every_scenario_uses_pseudonyms_only() -> None:
    """The repo is public: scenario names start with TESTOWNER (organizations may be
    TESTOWNER ... LLC, governments COUNTY OF TEST...), street lines end in TEST ST."""
    bad = []
    for path in SCENARIOS:
        sc = yaml.safe_load(path.read_text())
        for part in ("sources", "then"):
            for _sid, tables in (sc.get(part) or {}).items():
                for row in tables.get("party", []):
                    n = str(row.get("raw_name", ""))
                    placeholder = not re.search(r"[A-Za-z]{2}", n)  # names nobody
                    if n and not placeholder and "TESTOWNER" not in n.upper():
                        bad.append(f"{path.name}: {n}")
                for table in ("address",):
                    for row in tables.get(table, []):
                        line = str(row.get("line1") or "")
                        if line and not line.upper().endswith("TEST ST"):
                            bad.append(f"{path.name}: {line}")
                for row in tables.get("business", []):
                    if "TESTOWNER" not in str(row.get("name", "")).upper():
                        bad.append(f"{path.name}: business {row.get('name')}")
    assert bad == []


def test_the_harness_fails_a_wrong_expectation(tmp_path: Path) -> None:
    """A scenario run that cannot fail proves nothing: flip one answer and it must fail."""
    sc = _load(Path(__file__).parent / "scenarios" / "grade_name_zip.yaml")
    lake, db = tmp_path / "lake", tmp_path / "i.duckdb"
    write_sources(lake, sc["sources"])
    con = _index(lake, db)
    cfg = _config(tmp_path, {})
    good = sc["expect"][0]
    bad = copy.deepcopy(good)
    bad["grade"]["grade"] = "A"
    assert check(con, good, cfg, {}, 0) == []
    assert check(con, bad, cfg, {}, 0) == ["grade.grade: got 'B', want 'A'"]
    lead = {"lead": {"name": "TESTOWNER ALPHA SMITH", "state": "OH", "fields": {"debts": 7}}}
    assert check(con, lead, cfg, {}, 0) == ["lead TESTOWNER ALPHA SMITH.debts: got 1, want 7"]
    con.close()
