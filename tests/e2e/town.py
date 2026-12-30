"""A made-up town whose every fact is written here, for the 200 questions in questions/*.yaml
(test_questions.py). Each question's answer is worked out by hand from this file, never copied
from what a tool said.

Four states, each with a different amount of record behind it:
    OH 39001  owners, recorder, tax list, sheriff sales, business registry, civil court: nearly
              everything
    FL 12017  owners and a civil court, no recorder
    IN 18001  owners only
    KY 21001  a crowd: 150 owners, each with one judgment to the same creditor, for size
"""

from __future__ import annotations

from typing import Any

Row = dict[str, Any]
Sources = dict[str, dict[str, list[Row]]]
T = "TESTOWNER "
OWN, REC, TAX = "oh.testcounty.parcels", "oh.testcounty.recorder", "oh.testcounty.taxlist"
SALE, SOS, CIV = "oh.testcounty.sheriff_sales", "oh.test.sos", "oh.testcounty.civil"
# a registered civil court: the judgment rules know courts by name (config/debt_kinds.yaml)
FOWN, FCIV, IOWN = "fl.citrus.parcels", "fl.citrus.civil", "in.testcounty.parcels"
LIST, UNCL, LAND, PAID = (
    "oh.testcounty.excess_proceeds",
    "oh.testcounty.unclaimed_funds_owners",
    "oh.testcounty.forfeited_land",
    "oh.cincinnati.vendor_payments",
)
KOWN, KREC, BK = "ky.testcounty.parcels", "ky.testcounty.recorder", "us.ohnb.rss"
CROWD = 150


class Town:
    def __init__(self) -> None:
        self.s: Sources = {}

    def add(self, src: str, table: str, **row: Any) -> None:
        self.s.setdefault(src, {}).setdefault(table, []).append(row)

    def party(self, src: str, pid: str, name: str, line: str = "", zip5: str = "43001",
              kind: str = "unknown") -> None:  # fmt: skip
        """A name on one source; `line` is "1 ELM", stored as "1 ELM TEST ST"."""
        row: Row = {"party_id": pid, "raw_name": name, "party_kind": kind}
        if line:
            row["address_id"] = self.address(src, line, zip5)
        self.add(src, "party", **row)

    def address(self, src: str, line: str, zip5: str) -> str:
        aid = f"{line} {zip5}".replace(" ", "-")
        state = {"4": "OH", "3": "FL"}.get(zip5[0], "OH")
        state = {"43": "OH", "34": "FL", "46": "IN", "40": "KY"}.get(zip5[:2], state)
        rows = self.s.setdefault(src, {}).setdefault("address", [])
        if not any(r["address_id"] == aid for r in rows):
            rows.append({"address_id": aid, "line1": f"{line} TEST ST", "city": "TESTVILLE",
                         "state": state, "zip5": zip5})  # fmt: skip
        return aid

    def parcel(self, src: str, uid: str, owners: list[str], line: str, value: int | None,
               zip5: str = "43001", homestead: bool | None = None, year: int = 2025,
               ) -> None:  # fmt: skip
        self.add(src, "parcel", parcel_uid=uid, jurisdiction=uid.split("-")[0],
                 situs_address_id=self.address(src, line, zip5))  # fmt: skip
        if value is not None:
            self.add(src, "parcel_assessment", parcel_uid=uid, tax_year=year,
                     appraised_total=value, homestead=homestead)  # fmt: skip
        for o in owners:
            self.add(src, "owner_snapshot", party_id=o, parcel_uid=uid)

    def doc(self, uid: str, kind: str, on: str, parcel: str = "", amount: int | None = None,
            raw: str | None = None, src: str = REC, refs: tuple[str, str] | None = None,
            paid: int | None = None,
            **roles: str) -> None:  # fmt: skip
        """A recorded document; roles are role="party_id" ("a,b" for two parties)."""
        self.add(src, "instrument", instrument_uid=uid, doc_type=kind, recorded_on=on,
                 doc_type_raw=raw,
                 principal_amount=amount, consideration=paid)  # fmt: skip
        for role, ids in roles.items():
            for pid in ids.split(","):
                self.add(src, "instrument_party", instrument_uid=uid, party_id=pid, role=role)
        if parcel:
            self.add(src, "instrument_parcel", instrument_uid=uid, parcel_uid=parcel)
        if refs:
            self.add(src, "instrument_ref", from_uid=uid, to_uid=refs[0], ref_type=refs[1])

    def suit(self, src: str, n: str, filed: str, plaintiff: str, defendants: str,
             won: int | None = None, entered: str = "",
             status: str | None = None) -> None:  # fmt: skip
        self.add(src, "court_case", case_uid=n, case_number_raw=n.upper(), filed_on=filed,
                 court_id=f"{src.split('.')[0]}.test.civil", nature_of_suit="CONTRACT",
                 status=status)  # fmt: skip
        self.add(src, "case_party", case_uid=n, party_id=plaintiff, role="plaintiff")
        for d in defendants.split(","):
            self.add(src, "case_party", case_uid=n, party_id=d, role="defendant")
        if entered:
            self.add(src, "judgment", judgment_uid=f"j-{n}", case_uid=n, entered_on=entered,
                     principal=won, judgment_type="default")  # fmt: skip


def _ohio(t: Town) -> None:
    # creditors and lenders named by the recorder
    t.party(REC, "bank", T + "FIRST BANK NA", "900 MAIN", kind="org")
    t.party(REC, "credit", T + "CREDIT LLC", "901 MAIN", kind="org")
    t.party(REC, "buyer", T + "PAPER BUYER LLC", "902 MAIN", kind="org")
    t.party(REC, "irs", "INTERNAL REVENUE SERVICE", kind="org")
    t.party(REC, "roofer", T + "ROOFING INC", "903 MAIN", kind="org")

    # 1 ADA BELL: 300,000 home, a 120,000 mortgage, then a 40,000 and a 15,000 judgment.
    t.party(OWN, "ada", T + "ADA BELL", "1 ELM")
    t.parcel(OWN, "39001-01", ["ada"], "1 ELM", 300_000, homestead=True)
    t.party(REC, "ada-r", T + "ADA BELL", "1 ELM")
    t.doc("m01", "MORTGAGE", "2015-04-01", "39001-01", 120_000, borrower="ada-r", lender="bank")
    t.doc("j01a", "JUDGMENT_LIEN", "2022-05-02", "39001-01", 40_000, debtor="ada-r",
          creditor="credit")  # fmt: skip
    t.doc("j01b", "JUDGMENT_LIEN", "2023-06-01", "39001-01", 15_000, debtor="ada-r",
          creditor="roofer")  # fmt: skip

    # 2 BEN and CARA COLE own together: the 100,000 mortgage was released in 2020; BEN alone
    # owes a 22,000 judgment.
    t.party(OWN, "ben", T + "BEN COLE", "2 ELM")
    t.party(OWN, "cara", T + "CARA COLE", "2 ELM")
    t.parcel(OWN, "39001-02", ["ben", "cara"], "2 ELM", 180_000, homestead=False)
    t.party(REC, "ben-r", T + "BEN COLE", "2 ELM")
    t.party(REC, "cara-r", T + "CARA COLE", "2 ELM")
    t.doc("m02", "MORTGAGE", "2016-02-01", "39001-02", 100_000, borrower="ben-r,cara-r",
          lender="bank")  # fmt: skip
    t.doc("r02", "RELEASE", "2020-08-01", "39001-02", refs=("m02", "releases"))
    t.doc("j02", "JUDGMENT_LIEN", "2021-09-01", "39001-02", 22_000, debtor="ben-r",
          creditor="credit")  # fmt: skip

    # 3 DEE FOX JR owns; the judgment is against DEE FOX SR, at the same address, on no parcel.
    t.party(OWN, "dee", T + "DEE FOX JR", "3 ELM")
    t.parcel(OWN, "39001-03", ["dee"], "3 ELM", 90_000)
    t.party(REC, "deesr", T + "DEE FOX SR", "3 ELM")
    t.doc("j03", "JUDGMENT_LIEN", "2022-01-10", amount=12_000, debtor="deesr", creditor="credit")

    # 4 EVE GRAY: 250,000, under a 200,000 mortgage, a 60,000 IRS lien and a 30,000 second.
    t.party(OWN, "eve", T + "EVE GRAY", "4 ELM")
    t.parcel(OWN, "39001-04", ["eve"], "4 ELM", 250_000)
    t.party(REC, "eve-r", T + "EVE GRAY", "4 ELM")
    t.doc("m04", "MORTGAGE", "2018-03-01", "39001-04", 200_000, borrower="eve-r", lender="bank")
    t.doc("t04", "TAX_LIEN_FEDERAL", "2023-02-01", "39001-04", 60_000, debtor="eve-r",
          creditor="irs")  # fmt: skip
    t.doc("m04b", "MORTGAGE", "2024-07-01", "39001-04", 30_000, borrower="eve-r",
          lender="credit")  # fmt: skip

    # 5 FINN HART: sued, then quitclaimed 5 ELM for $10 to an LLC FINN manages.
    t.party(REC, "finn-r", T + "FINN HART", "50 OAK")
    t.party(REC, "hh-r", T + "HART HOLDINGS LLC", "50 OAK", kind="org")
    t.party(OWN, "hh", T + "HART HOLDINGS LLC", "50 OAK", kind="org")
    t.parcel(OWN, "39001-05", ["hh"], "5 ELM", 400_000)
    t.doc("j05", "JUDGMENT_LIEN", "2021-03-01", amount=75_000, debtor="finn-r",
          creditor="credit")  # fmt: skip
    t.doc("d05", "DEED", "2021-06-15", "39001-05", raw="QUIT CLAIM DEED", paid=10, grantor="finn-r",
          grantee="hh-r")  # fmt: skip
    t.add(SOS, "business", sos_id="b1", name=T + "HART HOLDINGS LLC", status="ACTIVE",
          formed_on="2021-05-20",
          principal_address_id=t.address(SOS, "50 OAK", "43001"))  # fmt: skip
    t.party(SOS, "finn-s", T + "FINN HART", "50 OAK")
    t.add(SOS, "business_role", sos_id="b1", party_id="finn-s", role="manager", title="MANAGER")

    # 6 GIL IVES: a judgment of 2019, then a chapter 7 of 2025.
    t.party(OWN, "gil", T + "GIL IVES", "6 ELM")
    t.parcel(OWN, "39001-06", ["gil"], "6 ELM", 130_000)
    t.party(REC, "gil-r", T + "GIL IVES", "6 ELM")
    t.doc("j06", "JUDGMENT_LIEN", "2019-10-01", "39001-06", 30_000, debtor="gil-r",
          creditor="credit")  # fmt: skip
    t.add(BK, "court_case", case_uid="ohnb:1:25-bk-6", court_id="ohnb",
          case_number_raw="25-bk-6", case_type="bk", filed_on="2025-08-01")  # fmt: skip
    t.party(BK, "gil-b", T + "GIL IVES")
    t.add(BK, "case_party", case_uid="ohnb:1:25-bk-6", party_id="gil-b", role="debtor")
    t.add(BK, "bankruptcy", case_uid="ohnb:1:25-bk-6", chapter="7", petition_on="2025-08-01")

    # 7 owned by an estate; no debt of record.
    t.party(OWN, "hal", "ESTATE OF " + T + "HAL JUDE", "7 ELM")
    t.parcel(OWN, "39001-07", ["hal"], "7 ELM", 160_000)

    # 8 IDA KERR: on the delinquent tax list, no liens.
    t.party(OWN, "ida", T + "IDA KERR", "8 ELM")
    t.parcel(OWN, "39001-08", ["ida"], "8 ELM", 70_000)
    t.add(TAX, "tax_delinquency_snapshot", parcel_uid="39001-08", certificate_no="TC-8",
          status_raw="DELINQUENT", times_listed=3, observed_on="2026-10-01")  # fmt: skip

    # 9 JAN LOTT: the 2017 mortgage is being foreclosed, sale set far ahead; a junior judgment.
    t.party(OWN, "jan", T + "JAN LOTT", "9 ELM")
    t.parcel(OWN, "39001-09", ["jan"], "9 ELM", 210_000)
    t.party(REC, "jan-r", T + "JAN LOTT", "9 ELM")
    t.doc("m09", "MORTGAGE", "2017-01-05", "39001-09", 140_000, borrower="jan-r", lender="bank")
    t.doc("j09", "JUDGMENT_LIEN", "2022-11-01", "39001-09", 8_000, debtor="jan-r",
          creditor="credit")  # fmt: skip
    t.add(SALE, "forced_sale", sale_uid="s09", parcel_uid="39001-09", foreclosed_uid="m09",
          scheduled_on="2099-01-15", sale_type="mortgage_judicial", opening_bid=95_000,
          record_key="9")  # fmt: skip

    # 10 KIM MOSS: sold by the sheriff in 2025, 55,000 left over.
    t.party(OWN, "kim", T + "KIM MOSS", "10 ELM")
    t.parcel(OWN, "39001-10", ["kim"], "10 ELM", 190_000)
    t.add(SALE, "forced_sale", sale_uid="s10", parcel_uid="39001-10", status="held",
          held_on="2025-03-10", scheduled_on="2025-03-10", sale_type="mortgage_judicial",
          winning_bid=175_000, surplus_amount=55_000, record_key="10")  # fmt: skip

    # 11-13 LEO NASH: three parcels, no debt.
    t.party(OWN, "leo", T + "LEO NASH", "11 ELM")
    for n, v in (("11", 100_000), ("12", 110_000), ("13", 120_000)):
        t.parcel(OWN, f"39001-{n}", ["leo"], f"{n} ELM", v)

    # 14 MIA OTT: a judgment whose amount the record does not give; a mortgage likewise.
    t.party(OWN, "mia", T + "MIA OTT", "14 ELM")
    t.parcel(OWN, "39001-14", ["mia"], "14 ELM", 150_000)
    t.party(REC, "mia-r", T + "MIA OTT", "14 ELM")
    t.doc("m14", "MORTGAGE", "2019-05-01", "39001-14", borrower="mia-r", lender="bank")
    t.doc("j14", "JUDGMENT_LIEN", "2023-05-01", "39001-14", debtor="mia-r", creditor="credit")

    # 15 NED PARR: the only judgment was released.
    t.party(OWN, "ned", T + "NED PARR", "15 ELM")
    t.parcel(OWN, "39001-15", ["ned"], "15 ELM", 140_000)
    t.party(REC, "ned-r", T + "NED PARR", "15 ELM")
    t.doc("j15", "JUDGMENT_LIEN", "2020-02-01", "39001-15", 18_000, debtor="ned-r",
          creditor="credit")  # fmt: skip
    t.doc("r15", "RELEASE", "2022-02-01", "39001-15", refs=("j15", "releases"))

    # 16 QUILL SUPPLY LLC owns and owes; OWEN QUILL is its president, PAT REED its agent.
    t.party(OWN, "quill", T + "QUILL SUPPLY LLC", "16 ELM", kind="org")
    t.parcel(OWN, "39001-16", ["quill"], "16 ELM", 500_000)
    t.party(REC, "quill-r", T + "QUILL SUPPLY LLC", "16 ELM", kind="org")
    t.doc("j16", "JUDGMENT_LIEN", "2024-04-01", "39001-16", 90_000, debtor="quill-r",
          creditor="roofer")  # fmt: skip
    t.add(SOS, "business", sos_id="b2", name=T + "QUILL SUPPLY LLC", status="ACTIVE",
          formed_on="2010-01-01",
          principal_address_id=t.address(SOS, "16 ELM", "43001"))  # fmt: skip
    t.party(SOS, "owen-s", T + "OWEN QUILL", "17 OAK")
    t.party(SOS, "pat-s", T + "PAT REED", "18 OAK")
    t.add(SOS, "business_role", sos_id="b2", party_id="owen-s", role="officer", title="PRESIDENT")
    t.add(SOS, "business_role", sos_id="b2", party_id="pat-s", role="registered_agent",
          title="REGISTERED AGENT")  # fmt: skip

    # 17 PAM ROSS: a debtor of the same name lives elsewhere (name only).
    t.party(OWN, "pam", T + "PAM ROSS", "17 ELM")
    t.parcel(OWN, "39001-17", ["pam"], "17 ELM", 175_000)
    t.party(REC, "pam-r", T + "PAM ROSS", "77 FAR", "43999")
    t.doc("j17", "JUDGMENT_LIEN", "2023-08-01", amount=33_000, debtor="pam-r", creditor="credit")

    # 18 QUIN SHAW: a debtor of the same name at another street in the same ZIP.
    t.party(OWN, "quin", T + "QUIN SHAW", "18 ELM")
    t.parcel(OWN, "39001-18", ["quin"], "18 ELM", 220_000)
    t.party(REC, "quin-r", T + "QUIN SHAW", "88 NEAR")
    t.doc("j18", "JUDGMENT_LIEN", "2023-09-01", amount=27_000, debtor="quin-r",
          creditor="credit")  # fmt: skip

    # 19 the county left the owner's name out; 20 RAY TODD: no value on record.
    t.party(OWN, "blank", "39001 | 19")
    t.parcel(OWN, "39001-19", ["blank"], "19 ELM", 80_000)
    t.party(OWN, "ray", T + "RAY TODD", "20 ELM")
    t.parcel(OWN, "39001-20", ["ray"], "20 ELM", None)
    t.party(REC, "ray-r", T + "RAY TODD", "20 ELM")
    t.doc("j20", "JUDGMENT_LIEN", "2024-02-01", "39001-20", 9_500, debtor="ray-r",
          creditor="credit")  # fmt: skip

    # 21 SUE UHL: a mortgage of 1988 never released.
    t.party(OWN, "sue", T + "SUE UHL", "21 ELM")
    t.parcel(OWN, "39001-21", ["sue"], "21 ELM", 125_000)
    t.party(REC, "sue-r", T + "SUE UHL", "21 ELM")
    t.doc("m21", "MORTGAGE", "1988-06-01", "39001-21", 45_000, borrower="sue-r", lender="bank")

    # 22 TED VOSS: a roofer's lien and its suit's notice; bought in 2019 from LEO NASH.
    t.party(OWN, "ted", T + "TED VOSS", "22 ELM")
    t.parcel(OWN, "39001-22", ["ted"], "22 ELM", 260_000)
    t.party(REC, "ted-r", T + "TED VOSS", "22 ELM")
    t.party(REC, "leo-r", T + "LEO NASH", "11 ELM")
    t.doc("d22", "DEED", "2019-04-01", "39001-22", raw="WARRANTY DEED", paid=230_000,
          grantor="leo-r", grantee="ted-r")  # fmt: skip
    t.doc("l22", "MECHANICS_LIEN", "2025-02-01", "39001-22", 14_000, debtor="ted-r",
          creditor="roofer")  # fmt: skip
    t.doc("p22", "LIS_PENDENS", "2025-05-01", "39001-22", plaintiff="roofer", defendant="ted-r")

    # 23 UMA WEST: the judgment was assigned from CREDIT LLC to PAPER BUYER LLC.
    t.party(OWN, "uma", T + "UMA WEST", "23 ELM")
    t.parcel(OWN, "39001-23", ["uma"], "23 ELM", 170_000)
    t.party(REC, "uma-r", T + "UMA WEST", "23 ELM")
    t.doc("j23", "JUDGMENT_LIEN", "2022-03-01", "39001-23", 50_000, debtor="uma-r",
          creditor="credit")  # fmt: skip
    t.doc("a23", "ASSIGNMENT", "2024-03-01", "39001-23", refs=("j23", "assigns"),
          assignor="credit", assignee="buyer")  # fmt: skip

    # lists that name people: KIM MOSS on the county's excess-proceeds list, PAM ROSS (17 ELM) on
    # its unclaimed-funds list, a forfeited-land sale to SETH LAND, and a city paying QUILL SUPPLY.
    t.party(LIST, "kim-x", T + "KIM MOSS", "10 ELM")
    t.party(UNCL, "pam-u", T + "PAM ROSS", "17 ELM")
    t.party(LAND, "seth", T + "SETH LAND", "24 ELM")
    t.party(PAID, "quill-v", T + "QUILL SUPPLY LLC", "16 ELM", kind="org")

    # the civil court: CREDIT LLC against LEO NASH, still open, no judgment
    t.party(CIV, "leo-c", T + "LEO NASH", "11 ELM")
    t.party(CIV, "credit-c", T + "CREDIT LLC", kind="org")
    t.suit(CIV, "24-cv-11", "2024-09-01", "credit-c", "leo-c", status="OPEN")


def _others(t: Town) -> None:
    # Florida. VIC YORK: 35,000 judgment, two parcels. WES and XAN ZANE: one 48,000 judgment
    # against both. ADA BELL here is another person of that name, with no debt. YUL AMES: the
    # case was dismissed.
    for pid, name, line, uid, v in (
        ("vic", "VIC YORK", "1 PALM", "12017-01", 320_000),
        ("wes", "WES ZANE", "3 PALM", "12017-03", 275_000),
        ("ada-f", "ADA BELL", "4 PALM", "12017-04", 95_000),
        ("yul", "YUL AMES", "5 PALM", "12017-05", 205_000),
    ):
        t.party(FOWN, pid, T + name, line, "34450")
        t.parcel(FOWN, uid, [pid], line, v, "34450", homestead=pid == "vic")
    t.parcel(FOWN, "12017-02", ["vic"], "2 PALM", 80_000, "34450")
    t.party(FCIV, "fund", T + "FUNDING CORP", kind="org")
    for pid, name, line in (("vic-c", "VIC YORK", "1 PALM"), ("wes-c", "WES ZANE", "3 PALM"),
                            ("xan-c", "XAN ZANE", "3 PALM"),
                            ("yul-c", "YUL AMES", "5 PALM")):  # fmt: skip
        t.party(FCIV, pid, T + name, line, "34450")
    t.suit(FCIV, "24-ca-1", "2024-01-10", "fund", "vic-c", 35_000, "2024-06-01")
    t.suit(FCIV, "24-ca-3", "2024-02-10", "fund", "wes-c,xan-c", 48_000, "2024-07-01")
    t.suit(FCIV, "24-ca-5", "2024-03-10", "fund", "yul-c", status="DISMISSED")

    # Indiana: an owner, and nothing that could show a debt.
    t.party(IOWN, "zed", T + "ZED BOYD", "1 MAPLE", "46001")
    t.parcel(IOWN, "18001-01", ["zed"], "1 MAPLE", 115_000, "46001")

    # Kentucky's crowd: owner K<n> on parcel 21001-<n>, value 100,000 + n * 1,000, judgment
    # 5,000 + n * 100 to BIGCO LLC on 2024-01-15.
    t.party(KREC, "bigco", T + "BIGCO LLC", "1 TOWER", "40001", kind="org")
    for n in range(CROWD):
        name = f"{T}{chr(65 + n // 26)}{chr(65 + n % 26)}{chr(65 + n % 7)} CROWD"
        t.party(KOWN, f"k{n}", name, f"{n + 1} CROWD", "40001")
        t.parcel(KOWN, f"21001-{n:03}", [f"k{n}"], f"{n + 1} CROWD", 100_000 + n * 1000, "40001")
        t.party(KREC, f"kr{n}", name, f"{n + 1} CROWD", "40001")
        t.doc(f"kj{n}", "JUDGMENT_LIEN", "2024-01-15", f"21001-{n:03}", 5_000 + n * 100,
              src=KREC, debtor=f"kr{n}", creditor="bigco")  # fmt: skip


def town() -> Sources:
    t = Town()
    _ohio(t)
    _others(t)
    return t.s
