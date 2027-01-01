"""Made-up towns where every answer is known: how many real debtor -> owner links the
matcher finds, and how many it gets wrong.

A town is generated from a seed and the rates in config/fake_county_rates.yaml: households,
who owns what (homes, rentals, LLCs, trusts), how the assessor roll prints each owner, and
who owes a recorded debt and how that debt prints their name and address. Every name is
invented (given names from a fixed list, surnames made of syllables), so nothing here is a
real person. Because the town made each debtor, it knows the true links: a debtor and every
roll record that names the same person or company.

The matcher (equity.matching.resolve.run) reads the towns as one lake, exactly as it reads a
county's, and its matches are scored per town:

A link is a (debtor party, parcel) pair: the debtor owns the parcel, alone or with others.
A match to a parcel of the debtor's own household that the debtor does not own (a spouse's
home, the family company's rentals) counts neither way; a grown son's match to his father's
home is wrong.

  found        true links matched by any rule (auto or review)
  missed       true links not matched at all (1 - found / true)
  auto         true links matched by an auto rule
  wrong_auto   matched pairs that are not true links, by an auto rule
  wrong_review the same, by a review rule
  score        (auto + 0.5 review - wrong_auto - 0.25 wrong_review) / true

Run it with `uv run python -m tests.fake_county.town` (add `--bugs` for the planted bugs).
"""

from __future__ import annotations

import argparse
import random
import string
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[2]
RATES = ROOT / "config" / "fake_county_rates.yaml"
DEBTS = "zz.fake_debts"
PARCELS = "zz.fake_parcels"

# Given names: common, so the matcher's first-name list knows them, with the nicknames its
# nickname list knows (equity.matching.nicknames). Middle names are drawn from the same list.
MEN = ("WILLIAM", "ROBERT", "JAMES", "THOMAS", "RICHARD", "MICHAEL", "DAVID", "JOSEPH",
       "ANTHONY", "STEPHEN", "DANIEL", "RONALD", "JOHN", "CHARLES", "GEORGE", "EDWARD",
       "KENNETH", "PAUL", "MARK", "DONALD", "GARY", "LARRY", "FRANK", "RAYMOND", "WALTER",
       "HAROLD", "CARL", "ARTHUR", "ROGER", "GERALD")  # fmt: skip
WOMEN = ("MARGARET", "ELIZABETH", "KATHERINE", "SUSAN", "MARY", "PATRICIA", "LINDA",
         "BARBARA", "JENNIFER", "DOROTHY", "HELEN", "SANDRA", "DONNA", "CAROL", "RUTH",
         "SHARON", "LAURA", "SARAH", "DEBORAH", "JESSICA", "CYNTHIA", "ANGELA", "BRENDA",
         "PAMELA", "NICOLE", "JANET", "DIANE", "JOYCE", "VIRGINIA", "MARTHA")  # fmt: skip
NICKNAMES = {"WILLIAM": "BILL", "ROBERT": "BOB", "JAMES": "JIM", "THOMAS": "TOM",
             "RICHARD": "DICK", "MICHAEL": "MIKE", "DAVID": "DAVE", "JOSEPH": "JOE",
             "ANTHONY": "TONY", "STEPHEN": "STEVE", "DANIEL": "DAN", "RONALD": "RON",
             "MARGARET": "PEGGY", "ELIZABETH": "LIZ", "KATHERINE": "KATE",
             "SUSAN": "SUE"}  # fmt: skip
# Surnames: two invented syllables (ZORVAN, QUELLOW), less the two pairs that are surnames in
# the 1990 Census surname list (NOT_INVENTED).
HEADS = ("ZOR", "QUEL", "BRAX", "VEL", "DRUM", "KASS", "MIRR", "TOLV", "GREN", "HALD", "PRESK",
         "WULF", "YARR", "NOX", "FENN", "ORB", "TRASK", "VOSK", "JUNN", "PELT")  # fmt: skip
TAILS = ("VAN", "LIN", "OW", "ISK", "ETT", "ARD", "UNE", "OLM", "ASH", "ERBY", "INGTON",
         "LEY", "ABY", "OSS")  # fmt: skip
NOT_INVENTED = frozenset({"YARROW", "YARRINGTON"})
PARTICLES = ("DE", "VAN", "MC", "DEL")
STREETS = ("OAK", "ELM", "PINE", "CEDAR", "MAPLE", "BIRCH", "ASPEN", "WILLOW", "HAZEL",
           "LAUREL", "ALDER", "SPRUCE", "POPLAR", "LINDEN", "JUNIPER", "HOLLY", "SUMAC",
           "TAMARACK", "CHESTNUT", "SYCAMORE")  # fmt: skip
COMPANY_WORDS = ("HOLDINGS", "PROPERTIES", "RENTALS", "HOMES", "INVESTMENTS")


def rates() -> dict[str, dict[str, Any]]:
    """Each town's rates: the defaults with the town's own over them."""
    data = yaml.safe_load(RATES.read_text())
    return {name: {**data["defaults"], **own} for name, own in data["towns"].items()}


@dataclass
class Person:
    key: str
    given: str
    middle: str
    surname: str
    suffix: str = ""
    home: str = ""  # address key


@dataclass
class Town:
    """One town's lake rows and its true links."""

    name: str
    rows: dict[tuple[str, str], list[dict[str, Any]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    truth: set[tuple[str, str]] = field(default_factory=set)  # (debtor party, parcel)
    # (debtor party, parcel) of the debtor's own household that the debtor does not own (a
    # spouse's home, the family LLC's rentals): neither right nor wrong to match.
    neutral: set[tuple[str, str]] = field(default_factory=set)
    traits: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    debtors: set[str] = field(default_factory=set)


class Builder:
    def __init__(self, name: str, index: int, r: dict[str, Any]) -> None:
        self.r = r
        self.rng = random.Random(r["seed"])  # noqa: S311 - a seeded town, not a secret
        self.t = Town(name)
        self.p = name[:3]
        self.zips = [f"99{index}{k}0" for k in (1, 2, 3)]
        self.city = f"{name.upper()} TEST TOWN"
        self.places: dict[str, tuple[str, str]] = {}  # address key -> (line1, zip5)
        self.used: set[tuple[int, str, str]] = set()
        self.n = Counter[str]()
        self.surnames: set[str] = set()
        self.owned: dict[str, list[str]] = defaultdict(list)  # person/company key -> parcels
        self.held_as: dict[tuple[str, str], str] = {}  # (key, parcel) -> trust_tr / trust_named

    def chance(self, rate: str) -> bool:
        return self.rng.random() < float(self.r[rate])

    def uid(self, kind: str) -> str:
        self.n[kind] += 1
        return f"{self.p}-{kind}{self.n[kind]}"

    # places -------------------------------------------------------------------------------
    def place(self, zip5: str | None = None) -> str:
        while True:
            z = zip5 or self.rng.choice(self.zips)
            spot = (self.rng.randint(1, 999), self.rng.choice(STREETS), z)
            if spot not in self.used:
                self.used.add(spot)
                key = self.uid("place")
                self.places[key] = (f"{spot[0]} {spot[1]} TEST ST", spot[2])
                return key

    def address(self, source: str, line1: str, zip5: str) -> str:
        aid = self.uid("a")
        self.t.rows[(source, "address")].append(
            {"address_id": aid, "line1": line1, "city": self.city, "state": "ZZ", "zip5": zip5}
        )
        return aid

    # people -------------------------------------------------------------------------------
    def surname(self) -> str:
        if self.surnames and self.chance("surname_shared"):  # an unrelated household
            return self.rng.choice(sorted(self.surnames))
        while True:
            s = self.rng.choice(HEADS) + self.rng.choice(TAILS)
            if s in NOT_INVENTED:
                continue
            if self.chance("particle_surname"):
                s = f"{self.rng.choice(PARTICLES)} {s}"
            if s not in self.surnames:
                self.surnames.add(s)
                return s

    def person(self, surname: str, men: bool, home: str, given: str | None = None) -> Person:
        names = MEN if men else WOMEN
        g = given or self.rng.choice(names)
        m = self.rng.choice([n for n in names if n != g])
        return Person(self.uid("person"), g, m, surname, "", home)

    # rendering ----------------------------------------------------------------------------
    def roll_name(self, people: list[Person]) -> str:
        last_first = self.chance("owner_last_first")
        comma = last_first and self.chance("owner_comma")
        middle = self.chance("owner_middle")

        def one(p: Person, lead: bool) -> str:
            mid = f" {p.middle[0]}" if middle else ""
            suf = f" {p.suffix}" if p.suffix else ""
            if last_first:
                if lead:
                    return f"{p.surname}{',' if comma else ''} {p.given}{mid}{suf}"
                same = p.surname == people[0].surname
                return f"{p.given}{mid}" if same else f"{p.surname} {p.given}{mid}"
            return f"{p.given}{mid} {p.surname}{suf}"

        return " & ".join(one(p, i == 0) for i, p in enumerate(people))

    def debtor_name(self, p: Person, traits: set[str]) -> str:
        given = p.given
        if p.given in NICKNAMES and self.chance("debtor_nickname"):
            given = NICKNAMES[p.given]
            traits.add("nickname")
        surname = p.surname
        if " " in surname and self.chance("debtor_spacing"):
            surname = surname.replace(" ", "")
            traits.add("spacing")
        if self.chance("debtor_typo"):
            core = surname.split()[-1]
            i = self.rng.randrange(1, len(core) - 1)
            letter = self.rng.choice([c for c in string.ascii_uppercase if c != core[i]])
            surname = surname[: len(surname) - len(core)] + core[:i] + letter + core[i + 1 :]
            traits.add("typo")
        mid = ""
        if self.chance("debtor_middle_full"):
            mid = f" {p.middle}"
            traits.add("middle_full")
        elif self.chance("debtor_middle"):
            mid = f" {p.middle[0]}"
        suf = ""
        if p.suffix:
            if p.suffix == "JR" and self.chance("debtor_drops_suffix"):
                traits.add("suffix_dropped")
            else:
                suf = f" {p.suffix}"
        if self.chance("debtor_last_first"):
            traits.add("last_first")
            return f"{surname} {given}{mid}{suf}"
        return f"{given}{mid} {surname}{suf}"

    # the roll -----------------------------------------------------------------------------
    def owner(self, raw: str, mail: str, parcel: str, named: list[str]) -> str:
        from equity.matching.orgs import classify

        line1, zip5 = self.places[mail]
        if self.chance("mail_spelled_out"):
            line1 = line1.replace(" TEST ST", " TEST STREET")
        oid = self.uid("o")
        c = classify(raw)
        self.t.rows[(PARCELS, "party")].append({
            "party_id": oid, "raw_name": raw, "party_kind": c.party_kind, "org_form": c.org_form,
            "org_name_norm": c.org_name_norm, "address_id": self.address(PARCELS, line1, zip5),
        })  # fmt: skip
        self.t.rows[(PARCELS, "owner_snapshot")].append({"parcel_uid": parcel, "party_id": oid})
        for key in named:
            self.owned[key].append(parcel)
        return oid

    def parcel(self, situs: str) -> str:
        uid = self.uid("parcel")
        line1, zip5 = self.places[situs]
        self.t.rows[(PARCELS, "parcel")].append(
            {"parcel_uid": uid, "situs_address_id": self.address(PARCELS, line1, zip5)}
        )
        return uid

    # debts --------------------------------------------------------------------------------
    def debt(
        self, key: str, raw: str, home: str, traits: set[str], household: frozenset[str]
    ) -> None:
        from equity.matching.orgs import classify

        line: tuple[str, str] | None = None
        r = self.rng.random()
        at_home = float(self.r["debtor_at_home"])
        old = at_home + float(self.r["debtor_old_address"])
        box = old + float(self.r["debtor_po_box"])
        if r < at_home:
            traits.add("at_home")
            line1, zip5 = self.places[home]
            if self.chance("debtor_spelled_out"):
                line1 = line1.replace(" TEST ST", " TEST STREET")
                traits.add("spelled_out")
            elif self.chance("debtor_unit"):
                line1 = f"{line1} APT {self.rng.randint(1, 9)}"
                traits.add("unit")
            line = (line1, zip5)
        elif r < old:
            line = self.places[self.place()]
            traits.add("old_address")
        elif r < box:
            line = (f"PO BOX {self.rng.randint(10, 9999)}", self.places[home][1])
            traits.add("po_box")
        else:
            traits.add("no_address")
        did, inst = self.uid("d"), self.uid("i")
        c = classify(raw)
        self.t.rows[(DEBTS, "party")].append({
            "party_id": did, "raw_name": raw, "party_kind": c.party_kind, "org_form": c.org_form,
            "org_name_norm": c.org_name_norm,
            "address_id": self.address(DEBTS, *line) if line else None,
        })  # fmt: skip
        self.t.rows[(DEBTS, "instrument")].append({
            "instrument_uid": inst, "source_id": DEBTS, "doc_type": "TAX_LIEN_STATE",
            "recorded_on": "2025-06-02", "principal_amount": 1000 + self.rng.randint(0, 9000),
        })  # fmt: skip
        self.t.rows[(DEBTS, "instrument_party")].append(
            {"instrument_uid": inst, "party_id": did, "role": "debtor"}
        )
        if self.owned[key] and self.chance("debt_names_parcel"):
            traits.add("names_parcel")
            self.t.rows[(DEBTS, "instrument_parcel")].append(
                {"instrument_uid": inst, "parcel_uid": self.rng.choice(self.owned[key])}
            )
        self.t.debtors.add(did)
        for parcel in self.owned[key]:
            self.t.truth.add((did, parcel))
            how = self.held_as.get((key, parcel))
            self.t.traits[f"{did}|{parcel}"] = traits | {how} if how else traits
        self.t.neutral |= {(did, p) for p in household - set(self.owned[key])}

    # the town -----------------------------------------------------------------------------
    def build(self) -> Town:
        households: list[list[Person]] = []
        owners: list[list[Person]] = []
        renters: list[list[Person]] = []
        twins: list[Person] = []
        for _ in range(int(self.r["households"])):
            home = self.place()
            men = self.rng.random() < 0.5
            head = self.person(self.surname(), men, home)
            house = [head]
            if self.chance("spouse"):
                s = self.surname() if self.chance("spouse_keeps_surname") else head.surname
                house.append(self.person(s, not men, home))
            if men and self.chance("junior"):
                head.suffix = "SR"
                junior = self.person(head.surname, True, home, head.given)
                junior.middle, junior.suffix = head.middle, "JR"  # named for his father
                house.append(junior)
            households.append(house)
            (owners if self.chance("owns_home") else renters).append(house)
            if self.chance("same_name_twin"):
                twin = self.person(head.surname, men, self.place(), head.given)
                twins.append(twin)
        companies: dict[str, tuple[str, Person]] = {}
        company_of: dict[str, list[str]] = defaultdict(list)  # head key -> company keys
        rentals: list[str] = []
        for house in owners:
            head = house[0]
            adults = [p for p in house if p.suffix != "JR"]
            parcel = self.parcel(head.home)
            on_roll = adults if self.chance("joint_on_roll") else adults[:1]
            keys = [p.key for p in on_roll]
            mail = head.home
            if self.chance("owner_absentee"):  # the roll mails the bill elsewhere
                mail = self.place(f"9{self.zips[0][1:4]}9")
            if self.chance("trust_named"):
                self.owner(f"THE {head.surname} FAMILY TRUST", mail, parcel, keys)
                for k in keys:
                    self.held_as[(k, parcel)] = "trust_named"
            elif self.chance("trust_tr"):
                word = self.rng.choice((" TR", " TRUSTEE", " TTEE"))
                self.owner(self.roll_name(on_roll[:1]) + word, mail, parcel, keys[:1])
                self.held_as[(keys[0], parcel)] = "trust_tr"
            else:
                self.owner(self.roll_name(on_roll), mail, parcel, keys)
                if len(on_roll) > 1:
                    for k in keys[1:]:
                        self.t.traits[f"roll|{k}"].add("joint_second")
            if self.chance("landlord"):
                company = None
                if self.chance("company"):
                    word = self.rng.choice(COMPANY_WORDS)
                    company = (f"{head.surname} {self.rng.choice(STREETS)} {word}", head)
                    ck = self.uid("company")
                    companies[ck] = company
                    company_of[head.key].append(ck)
                for _ in range(self.rng.randint(1, 3)):
                    situs = self.place()
                    rentals.append(situs)
                    lot = self.parcel(situs)
                    if company:
                        self.owner(f"{company[0]} LLC", head.home, lot, [ck])
                    else:
                        self.owner(self.roll_name(on_roll), head.home, lot, keys)
        for house in renters:  # renters live at the rentals, while there are any
            if rentals:
                home = rentals.pop()
                for p in house:
                    p.home = home
        held: dict[str, frozenset[str]] = {}  # person key -> the household's parcels
        for house in households:
            keys = [p.key for p in house] + [c for p in house for c in company_of[p.key]]
            parcels = frozenset(x for k in keys for x in self.owned[k])
            for k in keys:
                held[k] = parcels
        for house in households:
            for p in house:
                is_owner = bool(self.owned[p.key])
                rate = "debt_junior" if p.suffix == "JR" else (
                    "debt_owner" if house in owners else "debt_renter")  # fmt: skip
                if self.chance(rate):
                    traits = set(self.t.traits.get(f"roll|{p.key}", set()))
                    if house in owners and not is_owner:
                        traits.add("not_on_roll")
                    household = frozenset() if p.suffix == "JR" else held[p.key]
                    self.debt(p.key, self.debtor_name(p, traits), p.home, traits, household)
        for twin in twins:
            if self.chance("debt_renter"):
                name = self.debtor_name(twin, {"twin"})
                self.debt(twin.key, name, twin.home, {"twin"}, frozenset())
        for ck, (cname, head) in companies.items():
            if self.chance("debt_company"):
                form = "LLC"
                traits = {"company"}
                if self.chance("company_form_spelled"):
                    form = self.rng.choice(("L.L.C.", "LIMITED LIABILITY COMPANY"))
                    traits.add("company_form")
                self.debt(ck, f"{cname} {form}", head.home, traits, held[ck])
        return self.t


def towns(names: list[str] | None = None) -> list[Town]:
    every = rates()
    chosen = names or list(every)
    return [Builder(n, i + 1, every[n]).build() for i, n in enumerate(every) if n in chosen]


COLUMNS: dict[str, dict[str, str]] = {
    "party": {"party_id": "VARCHAR", "raw_name": "VARCHAR", "party_kind": "VARCHAR",
              "org_form": "VARCHAR", "org_name_norm": "VARCHAR", "address_id": "VARCHAR"},
    "address": {"address_id": "VARCHAR", "line1": "VARCHAR", "city": "VARCHAR",
                "state": "VARCHAR", "zip5": "VARCHAR"},
    "instrument": {"instrument_uid": "VARCHAR", "source_id": "VARCHAR", "doc_type": "VARCHAR",
                   "recorded_on": "DATE", "principal_amount": "DECIMAL(14,2)"},
    "instrument_party": {"instrument_uid": "VARCHAR", "party_id": "VARCHAR", "role": "VARCHAR"},
    "instrument_parcel": {"instrument_uid": "VARCHAR", "parcel_uid": "VARCHAR"},
    "owner_snapshot": {"parcel_uid": "VARCHAR", "party_id": "VARCHAR"},
    "parcel": {"parcel_uid": "VARCHAR", "situs_address_id": "VARCHAR"},
}  # fmt: skip


def write_lake(all_towns: list[Town], lake: Path) -> None:
    """Every town's rows as one lake of two sources: the debts and the assessor roll."""
    con = duckdb.connect()
    tables: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for t in all_towns:
        for k, v in t.rows.items():
            tables[k] += v
    for (source, table), rows in sorted(tables.items()):
        cols = COLUMNS[table]
        folder = lake / source / table
        folder.mkdir(parents=True, exist_ok=True)
        con.execute(f"CREATE OR REPLACE TABLE t ({', '.join(f'{c} {k}' for c, k in cols.items())})")
        con.executemany(
            f"INSERT INTO t VALUES ({', '.join('?' for _ in cols)})",
            [[r.get(c) for c in cols] for r in rows],
        )
        con.execute(f"COPY t TO '{(folder / '0.parquet').as_posix()}' (FORMAT PARQUET)")
    con.close()


def run_matcher(lake: Path, out: Path) -> dict[tuple[str, str], str]:
    """The matcher on the towns' lake: each matched (debtor, parcel) pair and its best
    decision."""
    from equity.matching.resolve import run

    run(lake, out, [DEBTS], [PARCELS], parcel_on_lien=True)
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT debtor_party_id, parcel_uid, bool_or(decision = 'auto') "
        f"FROM '{(out / 'matches.parquet').as_posix()}' WHERE parcel_uid IS NOT NULL "
        "GROUP BY ALL"
    ).fetchall()
    con.close()
    return {(d, o): "auto" if auto else "review" for d, o, auto in rows}


@dataclass(frozen=True)
class Score:
    true: int
    found: int
    auto: int
    wrong_auto: int
    wrong_review: int

    @property
    def missed(self) -> float:
        return 1 - self.found / self.true if self.true else 0.0

    @property
    def score(self) -> float:
        review = self.found - self.auto
        value = self.auto + 0.5 * review - self.wrong_auto - 0.25 * self.wrong_review
        return value / self.true if self.true else 0.0


def score(town: Town, matches: dict[tuple[str, str], str]) -> Score:
    mine = {k: v for k, v in matches.items() if k[0] in town.debtors}
    found = [k for k in town.truth if k in mine]
    wrong = [v for k, v in mine.items() if k not in town.truth and k not in town.neutral]
    return Score(
        true=len(town.truth),
        found=len(found),
        auto=sum(mine[k] == "auto" for k in found),
        wrong_auto=wrong.count("auto"),
        wrong_review=wrong.count("review"),
    )


def missed_by_trait(town: Town, matches: dict[tuple[str, str], str]) -> dict[str, tuple[int, int]]:
    """For each trait a true link carries: (links with it, links with it the matcher missed)."""
    out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for d, o in town.truth:
        for trait in town.traits.get(f"{d}|{o}", set()) or {"plain"}:
            out[trait][0] += 1
            out[trait][1] += (d, o) not in matches
    return {k: (v[0], v[1]) for k, v in sorted(out.items())}


def measure(
    all_towns: list[Town], bug: AbstractContextManager[Any] | None = None
) -> dict[str, dict[tuple[str, str], str]]:
    """Each town's matches from one matcher run over all of them (bug: a planted bug, live
    for the run)."""
    with tempfile.TemporaryDirectory() as tmp:
        lake, out = Path(tmp) / "lake", Path(tmp) / "out"
        write_lake(all_towns, lake)
        with bug or nullcontext():
            matches = run_matcher(lake, out)
    return {t.name: matches for t in all_towns}


def _lines(all_towns: list[Town], found: dict[str, dict[tuple[str, str], str]]) -> Iterator[str]:
    yield "| Town | True links | Found | Missed | Auto | Wrong auto | Wrong review | Score |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|"
    total = Counter[str]()
    for t in all_towns:
        s = score(t, found[t.name])
        total.update(true=s.true, found=s.found, auto=s.auto, wa=s.wrong_auto,
                     wr=s.wrong_review)  # fmt: skip
        yield (f"| {t.name} | {s.true} | {s.found} | {s.missed:.0%} | {s.auto} | "
               f"{s.wrong_auto} | {s.wrong_review} | {s.score:.3f} |")  # fmt: skip
    s = Score(total["true"], total["found"], total["auto"], total["wa"], total["wr"])
    yield (f"| all | {s.true} | {s.found} | {s.missed:.0%} | {s.auto} | {s.wrong_auto} | "
           f"{s.wrong_review} | {s.score:.3f} |")  # fmt: skip


def total_score(all_towns: list[Town], found: dict[str, dict[tuple[str, str], str]]) -> float:
    scores = [score(t, found[t.name]) for t in all_towns]
    s = Score(*(sum(getattr(x, f) for x in scores) for f in
                ("true", "found", "auto", "wrong_auto", "wrong_review")))  # fmt: skip
    return s.score


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bugs", action="store_true", help="also run each planted bug")
    args = ap.parse_args(argv)
    all_towns = towns()
    found = measure(all_towns)
    print("\n".join(_lines(all_towns, found)))
    print("\n| Trait | True links | Missed |\n|---|---:|---:|")
    traits: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for t in all_towns:
        for k, (n, m) in missed_by_trait(t, found[t.name]).items():
            traits[k][0] += n
            traits[k][1] += m
    for k, (n, m) in sorted(traits.items()):
        print(f"| {k} | {n} | {m} ({m / n:.0%}) |")
    if args.bugs:
        from tests.fake_county.bugs import BUGS

        base = total_score(all_towns, found)
        print(f"\n| Planted bug | Score (base {base:.3f}) |\n|---|---:|")
        for name, (doc, make) in BUGS.items():
            print(f"| {name}: {doc} | {total_score(all_towns, measure(all_towns, make())):.3f} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
