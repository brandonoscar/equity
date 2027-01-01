"""Generate docs/gaps.md: for every state, which data layers the project has, partly has, or
lacks. Built from the registered adapters and the configs only (no machine state), so it is
built (`make pages`, or after each merge by .github/workflows/pages.yml), never committed:

    uv run python -m equity.gaps > docs/gaps.md

Layers, in the order a judgment buyer needs them:
  parcels      - owner of record and value (statewide layer, some counties, or none)
  fields       - which parcel facts the configs map: owner, property address, value,
                 homestead, land use, zoning code
  instruments  - recorded deeds, mortgages, satisfactions, liens (equity behind the lien)
  debts        - judgment, lien, tax and other debt lists by kind (config/debt_kinds.yaml)
  match runs   - the state's match runs (equity.matching.resolve STATES)
  bankruptcy   - federal bankruptcy court feeds
  entities     - Secretary of State business registry (LLC -> people)
  zoning       - zoning district maps (statewide layer, local layers, or none)
  ordinances   - links to zoning ordinances
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from equity.adapters.bis_davidson import PLATFORM as BIS_DAVIDSON_PLATFORM
from equity.adapters.bis_lookup import PLATFORM as BIS_PLATFORM
from equity.adapters.bis_namepick import PLATFORM as BIS_NAMEPICK_PLATFORM
from equity.adapters.burlington_press import PLATFORM as BURLINGTON_PLATFORM
from equity.adapters.ccs_asp import PLATFORM as CCS_ASP_PLATFORM
from equity.adapters.cds_public_inquiry import PLATFORM as CDS_PUBLIC_INQUIRY_PLATFORM
from equity.adapters.clatsop_records import PLATFORM as CLATSOP_PLATFORM
from equity.adapters.clerktrack import PLATFORM as CLERKTRACK_PLATFORM
from equity.adapters.cogov_index import PLATFORM as COGOV_PLATFORM
from equity.adapters.compiled_idx import PLATFORM as COMPILED_IDX_PLATFORM
from equity.adapters.computer_arts import PLATFORM as COMPUTER_ARTS_PLATFORM
from equity.adapters.cott_esearch import PLATFORM as COTT_ESEARCH_PLATFORM
from equity.adapters.duprocess import PLATFORM as DUPROCESS_PLATFORM
from equity.adapters.dutchess_clerk import PLATFORM as DUTCHESS_PLATFORM
from equity.adapters.eagleweb import PLATFORM as EAGLEWEB_PLATFORM
from equity.adapters.eagleweb_filing import PLATFORM as EAGLEWEB_FILING_PLATFORM
from equity.adapters.eagleweb_guest import PLATFORM as EAGLEWEB_GUEST_PLATFORM
from equity.adapters.eagleweb_liber import PLATFORM as EAGLEWEB_LIBER_PLATFORM
from equity.adapters.eagleweb_list import PLATFORM as EAGLEWEB_LIST_PLATFORM
from equity.adapters.edoctec_records import PLATFORM as EDOCTEC_PLATFORM
from equity.adapters.edoctec_webforms import PLATFORM as EDOCTEC_WEBFORMS_PLATFORM
from equity.adapters.fl.volusia_or import PLATFORM as VOLUSIA_PLATFORM
from equity.adapters.greenwood_docsearch import PLATFORM as GREENWOOD_PLATFORM
from equity.adapters.helion_drr import PLATFORM as HELION_PLATFORM
from equity.adapters.ims_probate import PLATFORM as IMS_PROBATE_PLATFORM
from equity.adapters.laserfiche_weblink import PLATFORM as LASERFICHE_PLATFORM
from equity.adapters.missoula_research import PLATFORM as MISSOULA_PLATFORM
from equity.adapters.mtcounty_webx import PLATFORM as MTCOUNTY_WEBX_PLATFORM
from equity.adapters.nc_nwpub import PLATFORM as NC_NWPUB_PLATFORM
from equity.adapters.nebraska_deeds_online import PLATFORM as NEBRASKA_PLATFORM
from equity.adapters.ny.westchester_land import PLATFORM as WESTCHESTER_LAND_PLATFORM
from equity.adapters.recorder_platform import platform_configs
from equity.adapters.socrata_parcels import api_config_paths, load_api_config
from equity.adapters.state_parcels import config_paths, load_config
from equity.adapters.tyler_research import PLATFORM as TYLER_RESEARCH_PLATFORM
from equity.adapters.wa_digital_archives import PLATFORM as WA_ARCHIVES_PLATFORM
from equity.config import CONFIG_DIR
from equity.coverage import STATES
from equity.geo import counties

LOCAL_ZONING = Path(__file__).resolve().parents[2] / "config" / "zoning" / "local_layers.json"

# Source-id prefixes for the non-parcel layers. A source counts for its state's two-letter
# prefix; us.* federal court feeds name their district (us.flmb -> FL).
_LISTED = ("ny.nyc.acris.", "pa.philadelphia.rtt", "pa.susquehanna.journal_deeds",
           "fl.hillsborough.or",
           "fl.hernando.or", "fl.putnam.or", "il.ptax.", "il.cook.sales",
           "il.cook.recorder_", "ut.utah.recorder_index", "md.sdat.",
           "in.dlgf.sales_disclosures", "tx.harris.clerk.rp", "ky.fayette.recorder_",
           "nj.union.recorder_index", "tx.aransas.recorder_index",
           "tx.burnet.recorder_index", "tx.calhoun.recorder_index",
           "tx.carson.recorder_index", "tx.colorado.recorder_index",
           "tx.dallam.recorder_index", "tx.delta.recorder_index",
           "tx.donley.recorder_index", "tx.mclennan.recorder_index",
           "tx.somervell.recorder_index", "tx.taylor.recorder_index",
           "tx.williamson.recorder_index", "tx.andrews.recorder_index",
           "tx.ector.recorder_index", "tx.kaufman.recorder_index",
           "tx.lamar.recorder_index", "tx.mills.recorder_index",
           "tx.navarro.recorder_index", "tx.palo_pinto.recorder_index",
           "tx.randall.recorder_index", "tx.rockwall.recorder_index",
           "tx.winkler.recorder_index", "tx.wood.recorder_index",
           "az.yuma.recorder_index", "co.montrose.recorder_index",
           "id.ada.recorder_index", "id.blaine.recorder_index",
           "id.teton.recorder_index", "id.valley.recorder_index",
           "mi.wexford.recorder_index", "ny.orleans.recorder_index", "ny.wayne.recorder_index",
           "wa.garfield.recorder_index", "wa.lincoln.recorder_index",
           "ca.san_luis_obispo.recorder_index", "ok.cleveland.recorder_index",
           "ok.oklahoma.recorder_index", "nm.rio_arriba.recorder_index",
           "tx.potter.recorder_index", "id.bonneville.recorder_index",
           "nv.nye.recorder_index", "nv.lyon.recorder_index", "tx.lavaca.recorder_index",
           "tx.wichita.recorder_index",
           "ca.humboldt.recorder_index", "ca.inyo.recorder_index",
           "ca.calaveras.recorder_index",
           "al.shelby.recorder_index", "az.gila.recorder_index",
           "ca.del_norte.recorder_index", "ca.lake.recorder_index",
           "ca.san_benito.recorder_index", "ca.trinity.recorder_index",
           "co.costilla.recorder_index", "co.ouray.recorder_index",
           "co.rio_grande.recorder_index", "co.san_miguel.recorder_index",
           "fl.okaloosa.recorder_index", "ia.cerro_gordo.recorder_index",
           "ia.hamilton.recorder_index", "ks.reno.recorder_index",
           "mn.mille_lacs.recorder_index", "mt.gallatin.recorder_index",
           "mt.lake.recorder_index", "pa.beaver.recorder_index",
           "pa.cambria.recorder_index", "pa.lackawanna.recorder_index",
           "pa.lancaster.recorder_index",
           "de.sussex.recorder_index", "pa.chester.recorder_index",
           "ga.muscogee.recorder_index",
           "fl.indian_river.recorder_index", "fl.martin.recorder_index",
           "fl.wakulla.recorder_index", "ny.erie.clerk_index",
           "fl.okeechobee.recorder_index", "fl.walton.recorder_index",
           "nh.merrimack.recorder_index",
           "nv.churchill.recorder_index", "nv.elko.recorder_index",
           "co.eagle.recorder_index", "co.grand.recorder_index",
           "wa.chelan.recorder_index", "wa.douglas.recorder_index",
           "fl.osceola.recorder_index", "ri.cumberland.recorder_index", "ca.modoc.recorder_index",
           "ca.siskiyou.recorder_index",
           "ca.stanislaus.recorder_index",
           "fl.brevard.recorder_index", "fl.highlands.recorder_index",
           "nj.hudson.recorder_index", "sc.pickens.recorder_index",
           "pa.dauphin.recorder_index", "ca.nevada.recorder_index",
           "wa.pend_oreille.recorder_index", "wa.wahkiakum.recorder_index",
           "ca.san_mateo.recorder_index", "ca.orange.recorder_index",
           "oh.hamilton.recorder_index", "sc.horry.recorder_index",
           "ms.desoto.recorder_index", "fl.santa_rosa.recorder_index",
           "fl.duval.recorder_index",
           "ca.stanislaus.recorder_index", "nv.lyon.recorder_index",
           "nj.salem.recorder_index",
           "pa.carbon.journal_mortgages", "pa.wayne.journal_deeds")  # fmt: skip
# Plus each county config of the Nebraska Deeds Online platform (config/recorders/ne.*) and of
# the day-index vendors (BIS The Lookup and name-pick NC, eDocTec TX, DuProcess MS, Helion OR
# and NV, Computer Arts ID, mtcounty.com MT, BIS The Lookup TN, Missoula MT, Courthouse
# Computer Systems ASP NC, Burlington NJ PRESS, Dutchess NY clerk, Westchester NY land records,
# Volusia FL records, Clatsop OR records, Greenwood SC deeds, Cowlitz WA Laserfiche WebLink,
# WA State Archives land records, Creative Data Solutions Public Inquiry FL, Cott eSearch SC).
INSTRUMENT_SOURCES = _LISTED + tuple(
    str(d["source_id"])
    for platform in (
        NEBRASKA_PLATFORM,
        BIS_PLATFORM,
        EDOCTEC_PLATFORM,
        DUPROCESS_PLATFORM,
        EAGLEWEB_PLATFORM,
        VOLUSIA_PLATFORM,
        COTT_ESEARCH_PLATFORM,
        HELION_PLATFORM,
        CLATSOP_PLATFORM,
        MISSOULA_PLATFORM,
        GREENWOOD_PLATFORM,
        NC_NWPUB_PLATFORM,
        COMPUTER_ARTS_PLATFORM,
        EAGLEWEB_FILING_PLATFORM,
        BIS_NAMEPICK_PLATFORM,
        MTCOUNTY_WEBX_PLATFORM,
        BIS_DAVIDSON_PLATFORM,
        EAGLEWEB_LIBER_PLATFORM,
        CCS_ASP_PLATFORM,
        BURLINGTON_PLATFORM,
        DUTCHESS_PLATFORM,
        WESTCHESTER_LAND_PLATFORM,
        IMS_PROBATE_PLATFORM,
        TYLER_RESEARCH_PLATFORM,
        LASERFICHE_PLATFORM,
        COGOV_PLATFORM,
        EDOCTEC_WEBFORMS_PLATFORM,
        CLERKTRACK_PLATFORM,
        EAGLEWEB_GUEST_PLATFORM,
        EAGLEWEB_LIST_PLATFORM,
        WA_ARCHIVES_PLATFORM,
        CDS_PUBLIC_INQUIRY_PLATFORM,
    )
    for d in platform_configs(platform)
)
# Plus each Compiled Technologies IDX county (config/recorders/oh.*, wv.*: platform compiled_idx).
INSTRUMENT_SOURCES += tuple(str(d["source_id"]) for d in platform_configs(COMPILED_IDX_PLATFORM))
ENTITY_SUFFIX = ".business"  # *.sos.business, pa.dos.business, dc.dlcp.business
ORDINANCE_SUFFIX = ".code_links"
FIELD_FLAGS = (
    ("owner", ("owner1",)),
    ("address", ("situs_line1", "situs_full")),
    ("value", ("total_value", "assessed_value", "land_value")),
    ("homestead", ("homestead",)),
    ("land use", ("land_use_code", "land_use_desc")),
    ("zoning", ("zoning",)),
    ("building", ("year_built", "living_sqft", "residential_units", "building_count")),
)


@dataclass(frozen=True)
class StateGaps:
    state: str
    parcels: str
    fields: tuple[str, ...]
    instruments: tuple[str, ...]
    debts: tuple[tuple[str, int], ...]  # (debt kind, number of sources), by kind
    bankruptcy: tuple[str, ...]
    entities: tuple[str, ...]
    zoning: str
    ordinances: tuple[str, ...]
    runs: tuple[str, ...] = ()


def _state_of(source_id: str) -> str:
    head = source_id.split(".")
    if head[0] == "us" and len(head) > 1:
        # A court feed names its court (us.flmb.rss -> FL); other federal sources are national.
        return head[1][:2].upper() if head[-1] == "rss" else "US"
    return head[0].upper()


def build(
    source_ids: Iterable[str],
    local_zoning: Path = LOCAL_ZONING,
    kinds: dict[str, str] | None = None,
    runs: Iterable[str] = (),
    instrument_ids: Iterable[str] = (),
) -> list[StateGaps]:
    """instrument_ids: deed and mortgage sources the match runs read (resolve.STATES "deeds"
    and "mortgages"), counted as deeds / mortgages besides the INSTRUMENT_SOURCES prefixes."""
    read_instruments = set(instrument_ids)
    ids = sorted(set(source_ids))
    debt_kind = kinds or {}
    run_names = sorted(set(runs))
    by_state: dict[str, list[str]] = defaultdict(list)
    for sid in ids:
        by_state[_state_of(sid)].append(sid)
    paths = config_paths() + sorted((CONFIG_DIR / "bulk").glob("*.yaml"))
    configs = {c.source_id: c for c in (load_config(p) for p in paths)}
    # Open-data parcel tables (Socrata, CKAN) use the same field vocabulary.
    configs |= {c.source_id: c for c in (load_api_config(p).base for p in api_config_paths())}
    county_total: dict[str, int] = defaultdict(int)
    for c in counties():
        county_total[c.state] += 1
    local: dict[str, int] = defaultdict(int)
    if local_zoning.exists():
        for e in json.loads(local_zoning.read_text()).get("layers", []):
            local[e["state_fips"]] += 1
    fips_of = {c.state: c.state_fips for c in counties()}
    out = []
    for st in STATES:
        mine = by_state.get(st, [])
        parcel_ids = [s for s in mine if s.endswith(".parcels")]
        statewide = [s for s in parcel_ids if ".statewide." in s]
        if st == "TX" and parcel_ids:
            statewide = parcel_ids
        if statewide:
            parcels = "statewide"
        elif parcel_ids:
            parcels = f"{len(parcel_ids)} of {county_total[st]} counties"
        else:
            parcels = "none"
        mapped: set[str] = set()
        # Owner tables that are not parcel layers (hi.honolulu.owners) carry owners too.
        owner_ids = parcel_ids + [s for s in mine if s.endswith(".owners")]
        for sid in owner_ids:
            cfg = configs.get(sid)
            names = (
                set(cfg.fields) if cfg else {"owner1", "total_value"}
            )  # hand-written: WV, TX, HI
            mapped |= {flag for flag, keys in FIELD_FLAGS if names & set(keys)}
        zone_state = [s for s in mine if s.endswith(".zoning")]
        n_local = local.get(fips_of.get(st, ""), 0)
        if zone_state:
            zoning = "statewide" + (f" + {n_local} local" if n_local else "")
        elif n_local:
            zoning = f"{n_local} local layers"
        else:
            zoning = "none"
        out.append(StateGaps(
            state=st,
            parcels=parcels,
            fields=tuple(f for f, _ in FIELD_FLAGS if f in mapped),
            instruments=tuple(s for s in mine
                              if s.startswith(INSTRUMENT_SOURCES) or s in read_instruments),
            debts=tuple(sorted(Counter(debt_kind[s] for s in mine if s in debt_kind).items())),
            bankruptcy=tuple(s for s in mine if s.startswith("us.") and s.endswith(".rss")),
            entities=tuple(s for s in mine if s.endswith(ENTITY_SUFFIX)),
            zoning=zoning,
            ordinances=tuple(s for s in mine if s.endswith(ORDINANCE_SUFFIX)),
            runs=tuple(r for r in run_names if r.split("-", 1)[0] == st),
        ))  # fmt: skip
    return out


def _cell(values: tuple[str, ...]) -> str:
    return "<br>".join(f"`{v}`" for v in values) if values else "—"


def _kinds(debts: tuple[tuple[str, int], ...]) -> str:
    return "<br>".join(f"{k} ({n})" for k, n in debts) if debts else "—"


def render(rows: list[StateGaps]) -> str:
    def count(pred: Callable[[StateGaps], object]) -> int:
        return sum(1 for r in rows if pred(r))

    n = len(rows)
    lines = [
        "# Data gaps by state",
        "",
        "Generated by `uv run python -m equity.gaps` from the registered adapters and the "
        "configs (rebuilt after each merge). Do not edit by hand. Debts are counted by kind from "
        "`config/debt_kinds.yaml` (number of sources). Source research for the missing layers "
        "is in `docs/sources/` and `reports/`.",
        "",
        "| Layer | States with any | Statewide (for owners: statewide with owners) |",
        "|---|---|---|",
        f"| Parcels | {count(lambda r: r.parcels != 'none')} of {n} | "
        f"{count(lambda r: r.parcels == 'statewide')} |",
        f"| Parcel owner names mapped | {count(lambda r: 'owner' in r.fields)} | "
        f"{count(lambda r: r.parcels == 'statewide' and 'owner' in r.fields)} |",
        f"| Property address mapped | {count(lambda r: 'address' in r.fields)} | |",
        f"| Homestead mapped | {count(lambda r: 'homestead' in r.fields)} | |",
        f"| Land use mapped | {count(lambda r: 'land use' in r.fields)} | |",
        f"| Recorded deeds / mortgages | {count(lambda r: r.instruments)} | 0 |",
        f"| Debt lists (any kind) | {count(lambda r: r.debts)} | |",
        f"| Court judgments | {count(lambda r: 'court_judgment' in dict(r.debts))} | |",
        f"| Bankruptcy court feeds | {count(lambda r: r.bankruptcy)} | |",
        f"| Business registry | {count(lambda r: r.entities)} | {count(lambda r: r.entities)} |",
        f"| Match runs | {count(lambda r: r.runs)} | |",
        f"| Zoning maps | {count(lambda r: r.zoning != 'none')} | "
        f"{count(lambda r: r.zoning.startswith('statewide'))} |",
        f"| Ordinance links | {count(lambda r: r.ordinances)} | {count(lambda r: r.ordinances)} |",
        "",
        "Federal sources (FJC civil judgments, EPA judicial cases, SBA 7(a)/504 and PPP "
        "charge-offs) are national and read by every match run; they are not counted per "
        "state. CourtListener bankruptcy dockets (us.courtlistener.bankruptcy_dockets) give "
        "every state with a bankruptcy court a screen, including those with no RSS feed; the "
        "Bankruptcy column lists RSS feeds only. HUD REO (us.hud.fha_reo) is loaded but no "
        "match run reads it.",
        "",
        "| State | Parcels | Fields mapped | Deeds / mortgages | Debts by kind | Bankruptcy | "
        "Business registry | Match runs | Zoning maps | Ordinances |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r.state} | {r.parcels} | {', '.join(r.fields) or '—'} | "
            f"{_cell(r.instruments)} | {_kinds(r.debts)} | {_cell(r.bankruptcy)} | "
            f"{_cell(r.entities)} | {_cell(r.runs)} | {r.zoning} | {_cell(r.ordinances)} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    from equity.adapters.registry import REGISTRY
    from equity.matching.resolve import STATES as RUNS
    from equity.matching.resolve import debt_kinds

    ids = [c.source_id for c in REGISTRY]
    deeds = {s for spec in RUNS.values() for key in ("deeds", "mortgages")
             for s in spec.get(key) or []}  # fmt: skip
    sys.stdout.write(render(build(ids, kinds=debt_kinds(), runs=RUNS, instrument_ids=deeds)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
