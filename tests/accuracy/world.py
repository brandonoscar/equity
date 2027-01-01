"""The fast accuracy set's synthetic world: made-up records in the lake's shapes (tests/e2e/world)
and one case per known way the software has been wrong, unknown or right in the 600-case audit
(docs/accuracy.md). Every name is a TESTOWNER-style pseudonym and every street ends in TEST ST.

A case is the audit's shape (kind, subject, expected) plus `cause`, the audit leak it stands
for, and `want`: the outcome the software gives today, locked (test_fast). A fix that turns a
miss into a match fails the lock on purpose: update `want` in the same pull request and raise
the floor in config/accuracy_floors.yaml.
"""

from __future__ import annotations

from typing import Any

from equity.audit_software import bk_case_uid, nyc_parcel_uid, phl_parcel_uid
from equity.schema.ids import stable_id

ACRIS = "ny.nyc.acris.real"
NYC_PARCELS = "ny.nyc.parcels"
PHL_PARCELS = "pa.philadelphia.parcels"
RTT = "pa.philadelphia.rtt"
WARRANTS = "ny.dtf.tax_warrants"
OATH = "ny.nyc.oath.judgments"
JUDGMENTS = "ny.testcounty.judgments"
NO_RECORDER = "oh.testcounty.parcels"  # a county with parcels and no recorded mortgages
BK = "us.courtlistener.bankruptcy_dockets"
SOS = "ny.sos.business"
LIEN_SALE = "ny.nyc.tax_lien_sale"
DOF_CHARGES = "ny.nyc.dof.past_due_charges"


class World:
    """Lake rows built a record at a time."""

    def __init__(self) -> None:
        self.sources: dict[str, dict[str, list[dict[str, Any]]]] = {}
        self._addresses: set[tuple[str, str]] = set()

    def rows(self, src: str, table: str) -> list[dict[str, Any]]:
        return self.sources.setdefault(src, {}).setdefault(table, [])

    def address(self, src: str, line1: str, city: str, state: str, zip5: str) -> str:
        aid = stable_id("addr", line1, zip5)
        if (src, aid) not in self._addresses:
            self._addresses.add((src, aid))
            self.rows(src, "address").append(
                {"address_id": aid, "line1": line1, "city": city, "state": state, "zip5": zip5}
            )
        return aid

    def party(self, src: str, name: str, key: str = "", address_id: str | None = None) -> str:
        pid = stable_id(src, name, key)
        row = {"party_id": pid, "raw_name": name}
        if address_id:
            row["address_id"] = address_id
        if row not in self.rows(src, "party"):
            self.rows(src, "party").append(row)
        return pid

    def parcel(self, src: str, puid: str, owner: str | None, fips: str,
               situs: str | None = None, mailing: str | None = None) -> str | None:  # fmt: skip
        self.rows(src, "parcel").append(
            {"parcel_uid": puid, "jurisdiction": fips, "situs_address_id": situs}
        )
        if owner is None:
            return None
        pid = self.party(src, owner, puid, mailing)
        self.rows(src, "owner_snapshot").append({"party_id": pid, "parcel_uid": puid})
        return pid

    def doc(self, src: str, uid: str, doc_type: str, recorded: str,
            parties: list[tuple[str, str]], parcels: list[str], raw: str | None = None,
            amount: float | None = None) -> None:  # fmt: skip
        self.rows(src, "instrument").append(
            {
                "instrument_uid": uid,
                "doc_type": doc_type,
                "doc_type_raw": raw or doc_type,
                "recorded_on": recorded,
                "principal_amount": amount,
            }
        )
        for role, name in parties:
            pid = self.party(src, name, uid)
            self.rows(src, "instrument_party").append(
                {"instrument_uid": uid, "party_id": pid, "role": role}
            )
        for p in parcels:
            self.rows(src, "instrument_parcel").append({"instrument_uid": uid, "parcel_uid": p})

    def ref(self, src: str, from_uid: str, to_uid: str, ref_type: str) -> None:
        self.rows(src, "instrument_ref").append(
            {"from_uid": from_uid, "to_uid": to_uid, "ref_type": ref_type}
        )


def lot(n: int) -> str:
    return f"1-100-{n}"


def nyc(n: int) -> str:
    return nyc_parcel_uid(lot(n))


def opa(n: int) -> str:
    return f"9000000{n:02d}"


def phl(n: int) -> str:
    return phl_parcel_uid(opa(n))


def warrant_uid(wid: str) -> str:
    return stable_id(WARRANTS, "lien", wid)


def oath_uid(ticket: str) -> str:
    return stable_id(OATH, "lien", ticket)


def build() -> tuple[World, list[dict[str, Any]]]:
    """The world and its cases."""
    w = World()
    cases: list[dict[str, Any]] = []

    def case(cid: str, kind: str, subject: dict[str, Any], expected: dict[str, Any],
             cause: str, want: str, *misses: str) -> None:  # fmt: skip
        want_ = {"outcome": want, "misses": list(misses)}
        cases.append({"id": cid, "kind": kind, "subject": subject, "expected": expected,
                      "cause": cause, "want": want_})  # fmt: skip

    nyc_zip = w.address(NYC_PARCELS, "1 MAIN TEST ST", "NEW YORK", "NY", "10001")
    for n in range(1, 12):
        w.parcel(NYC_PARCELS, nyc(n), f"TESTOWNER LOT{n}", "36061", situs=nyc_zip)

    # lot 1: a clean chain, a payoff linked to its mortgage, an assigned open mortgage
    w.doc(ACRIS, "1001", "DEED", "2010-01-05", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER ALPHA")], [nyc(1)])  # fmt: skip
    w.doc(ACRIS, "1002", "MORTGAGE", "2010-01-05", [("borrower", "TESTOWNER ALPHA"),
          ("lender", "TESTBANK ONE NA")], [nyc(1)], raw="MTGE", amount=300000)  # fmt: skip
    w.doc(ACRIS, "1003", "RELEASE", "2015-03-01", [("borrower", "TESTOWNER ALPHA"),
          ("lender", "TESTBANK ONE NA")], [nyc(1)], raw="SAT")  # fmt: skip
    w.ref(ACRIS, "1003", "1002", "releases")
    w.doc(ACRIS, "1004", "MORTGAGE", "2015-03-01", [("borrower", "TESTOWNER ALPHA"),
          ("lender", "TESTBANK TWO NA")], [nyc(1)], raw="MTGE", amount=250000)  # fmt: skip
    w.doc(ACRIS, "1005", "ASSIGNMENT", "2016-06-01", [("assignor", "TESTBANK TWO NA"),
          ("assignee", "TESTASSIGNEE TRUST")], [nyc(1)], raw="ASST")  # fmt: skip
    w.ref(ACRIS, "1005", "1004", "assigns")
    m1 = [{"document_id": "1002", "status": "satisfied", "recorded": "2010-01-05"},
          {"document_id": "1004", "status": "open", "recorded": "2015-03-01"}]  # fmt: skip
    case("nyc-title-clean", "title", {"bbl": lot(1)},
         {"owners": ["TESTOWNER ALPHA"], "last_deed": "1001", "mortgages": m1},
         "control: a clean chain, a linked payoff", "match")  # fmt: skip
    case("nyc-mortgage-linked-payoff", "mortgage", {"bbl": lot(1)},
         {"document_id": "1002", "status": "satisfied", "satisfied_by": "1003"},
         "control: a payoff that cites its mortgage by document id", "match")  # fmt: skip
    case("nyc-mortgage-assigned", "mortgage", {"bbl": lot(1)},
         {"document_id": "1004", "status": "open", "holder": ["TESTASSIGNEE TRUST"],
          "holder_from": "1005", "holder_from_cites": ["doc_id"]},
         "control: holder after an assignment linked by document id", "match")  # fmt: skip
    case("nyc-mortgage-not-on-parcel", "mortgage", {"bbl": lot(1)},
         {"document_id": "1099", "status": "open"},
         "NYC: mortgage not on parcel", "miss", "NYC: mortgage not on parcel")  # fmt: skip
    case("nyc-lienorder-clean", "lien_order", {"bbl": lot(1)},
         {"order": [{"document_id": "1004", "kind": "MTGE"}]},
         "control: one open mortgage", "match")  # fmt: skip

    # lot 2: a satisfaction that cites its mortgage by CRFN (not linked), an assignment too
    w.doc(ACRIS, "2001", "DEED", "2008-02-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER BRAVO")], [nyc(2)])  # fmt: skip
    w.doc(ACRIS, "2002", "MORTGAGE", "2008-02-01", [("borrower", "TESTOWNER BRAVO"),
          ("lender", "TESTBANK ONE NA")], [nyc(2)], raw="MTGE")  # fmt: skip
    w.doc(ACRIS, "2003", "RELEASE", "2012-05-01", [("borrower", "TESTOWNER BRAVO"),
          ("lender", "TESTBANK ONE NA")], [nyc(2)], raw="SAT")  # fmt: skip
    w.doc(ACRIS, "2004", "MORTGAGE", "2012-05-01", [("borrower", "TESTOWNER BRAVO"),
          ("lender", "TESTBANK TWO NA")], [nyc(2)], raw="MTGE")  # fmt: skip
    w.doc(ACRIS, "2005", "ASSIGNMENT", "2013-01-01", [("assignor", "TESTBANK TWO NA"),
          ("assignee", "TESTASSIGNEE TRUST")], [nyc(2)], raw="ASST")  # fmt: skip
    m2 = [{"document_id": "2002", "status": "satisfied", "recorded": "2008-02-01"},
          {"document_id": "2004", "status": "open", "recorded": "2012-05-01"}]  # fmt: skip
    case("nyc-title-sat-by-crfn", "title", {"bbl": lot(2)},
         {"owners": ["TESTOWNER BRAVO"], "last_deed": "2001", "mortgages": m2},
         "fixed: NYC satisfied mortgage shown open", "match")  # fmt: skip
    case("nyc-mortgage-sat-by-crfn", "mortgage", {"bbl": lot(2)},
         {"document_id": "2002", "status": "satisfied", "satisfied_by": "2003"},
         "fixed: NYC satisfaction cites its mortgage by CRFN / reel-page", "match")  # fmt: skip
    case("nyc-mortgage-assignment-by-crfn", "mortgage", {"bbl": lot(2)},
         {"document_id": "2004", "status": "open", "holder": ["TESTASSIGNEE TRUST"],
          "holder_from": "2005", "holder_from_cites": ["crfn"]},
         "NYC: holder after assignment differs: latest assignment cites it by CRFN", "miss",
         "NYC: holder after assignment differs: latest assignment cites it by CRFN / "
         "reel-page (not linked)")  # fmt: skip
    case("nyc-lienorder-sat-in-stack", "lien_order", {"bbl": lot(2)},
         {"order": [{"document_id": "2004", "kind": "MTGE"}]},
         "fixed: NYC mortgage the records show satisfied leaves the stack", "match")  # fmt: skip
    case("nyc-lienorder-cannot-know", "lien_order", {"bbl": lot(2)},
         {"order": [{"document_id": "2004", "kind": "MTGE"}], "cannot_know": ["2002"]},
         "a mortgage the audit cannot settle, closed by the one payoff that fits it",
         "match")  # fmt: skip

    # lot 3: two mortgages consolidated; the payoff cites the consolidation only
    w.doc(ACRIS, "3001", "DEED", "2005-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER CHARLIE")], [nyc(3)])  # fmt: skip
    for uid, day in (("3002", "2005-01-01"), ("3003", "2009-01-01")):
        w.doc(ACRIS, uid, "MORTGAGE", day, [("borrower", "TESTOWNER CHARLIE"),
              ("lender", "TESTBANK ONE NA")], [nyc(3)], raw="MTGE")  # fmt: skip
    w.doc(ACRIS, "3004", "MODIFICATION", "2009-01-01", [("other", "TESTOWNER CHARLIE"),
          ("other", "TESTBANK ONE NA")], [nyc(3)], raw="AGMT")  # fmt: skip
    w.ref(ACRIS, "3004", "3003", "modifies")
    w.doc(ACRIS, "3005", "RELEASE", "2019-01-01", [("borrower", "TESTOWNER CHARLIE"),
          ("lender", "TESTBANK ONE NA")], [nyc(3)], raw="SAT")  # fmt: skip
    w.ref(ACRIS, "3005", "3004", "releases")
    case("nyc-mortgage-consolidated", "mortgage", {"bbl": lot(3)},
         {"document_id": "3002", "status": "satisfied", "satisfied_by": "3005",
          "consolidated_into": "3004"},
         "NYC: satisfied mortgage shown open: satisfaction cites the consolidation", "miss",
         "NYC: satisfied mortgage shown open: satisfaction cites the consolidation, not this "
         "mortgage")  # fmt: skip

    # lot 4: a sold tax lien (TLS, mapped to OTHER) open, and one closed by its DTL
    w.doc(ACRIS, "4001", "DEED", "2001-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER DELTA")], [nyc(4)])  # fmt: skip
    w.doc(ACRIS, "4002", "MORTGAGE", "2001-01-01", [("borrower", "TESTOWNER DELTA"),
          ("lender", "TESTBANK ONE NA")], [nyc(4)], raw="MTGE")  # fmt: skip
    w.doc(ACRIS, "4003", "OTHER", "2018-06-01", [("other", "TESTCITY OF NEW YORK"),
          ("other", "TESTLIEN TRUST 2018")], [nyc(4)], raw="TLS")  # fmt: skip
    w.doc(ACRIS, "4004", "OTHER", "2014-06-01", [("other", "TESTCITY OF NEW YORK"),
          ("other", "TESTLIEN TRUST 2014")], [nyc(4)], raw="TLS")  # fmt: skip
    w.doc(ACRIS, "4005", "OTHER", "2016-01-01", [("other", "TESTLIEN TRUST 2014"),
          ("other", "TESTOWNER DELTA")], [nyc(4)], raw="DTL")  # fmt: skip
    tls = [{"document_id": "4003", "status": "open"},
           {"document_id": "4004", "status": "discharged"}]  # fmt: skip
    case("nyc-title-tls-open", "title", {"bbl": lot(4)},
         {"owners": ["TESTOWNER DELTA"], "last_deed": "4001",
          "mortgages": [{"document_id": "4002", "status": "open", "recorded": "2001-01-01"}],
          "tax_lien_certificates": tls},
         "NYC: open sold tax lien (TLS) not in the report", "miss",
         "NYC: open sold tax lien (TLS) not in the report: the document code is mapped to "
         "OTHER")  # fmt: skip
    case("nyc-lienorder-tls", "lien_order", {"bbl": lot(4)},
         {"order": [{"document_id": "4002", "kind": "MTGE"},
                    {"document_id": "4003", "kind": "TLS"}]},
         "NYC: open sold tax lien (TLS certificate) not in the stack", "miss",
         "NYC: open sold tax lien (TLS certificate) not in the stack: the document code is "
         "mapped to OTHER")  # fmt: skip
    case("nyc-taxsale-tls-open", "tax_sale", {"bbl": lot(4)},
         {"tax_lien_certificates": [tls[0]]},
         "open sold tax lien (TLS) loaded as OTHER: not in the lien stack", "miss",
         "open sold tax lien (TLS) loaded as OTHER: not in the lien stack")  # fmt: skip
    case("nyc-taxsale-tls-discharged", "tax_sale", {"bbl": lot(4)},
         {"tax_lien_certificates": [tls[1]]},
         "control: a TLS closed by its DTL discharge", "match")  # fmt: skip
    case("nyc-taxsale-tls-not-loaded", "tax_sale", {"bbl": lot(4)},
         {"tax_lien_certificates": [{"document_id": "4099", "status": "open"}]},
         "sold tax lien certificate (TLS) not loaded", "miss",
         "sold tax lien certificate (TLS) not loaded")  # fmt: skip

    # lot 5: federal liens, one released by its withdrawal
    w.doc(ACRIS, "5001", "DEED", "2003-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER ECHO")], [nyc(5)])  # fmt: skip
    w.doc(ACRIS, "5002", "STATUTORY_LIEN", "2017-01-01", [("creditor", "TESTFEDERAL AGENCY"),
          ("debtor", "TESTOWNER ECHO")], [nyc(5)], raw="FTL")  # fmt: skip
    w.doc(ACRIS, "5003", "STATUTORY_LIEN", "2012-01-01", [("creditor", "TESTFEDERAL AGENCY"),
          ("debtor", "TESTOWNER ECHO")], [nyc(5)], raw="FTL")  # fmt: skip
    w.doc(ACRIS, "5004", "RELEASE", "2014-01-01", [("creditor", "TESTFEDERAL AGENCY"),
          ("debtor", "TESTOWNER ECHO")], [nyc(5)], raw="WFL")  # fmt: skip
    w.ref(ACRIS, "5004", "5003", "releases")
    w.doc(ACRIS, "5005", "STATUTORY_LIEN", "2010-01-01", [("creditor", "TESTFEDERAL AGENCY"),
          ("debtor", "TESTOWNER ECHO")], [nyc(5)], raw="FTL")  # fmt: skip
    fed = [{"document_id": "5002", "status": "open"}, {"document_id": "5003", "status": "released"}]
    case("nyc-title-federal-liens", "title", {"bbl": lot(5)},
         {"owners": ["TESTOWNER ECHO"], "last_deed": "5001", "federal_liens": fed},
         "control: an open federal lien and one withdrawn", "match")  # fmt: skip
    case("nyc-title-federal-lien-release-unlinked", "title", {"bbl": lot(5)},
         {"owners": ["TESTOWNER ECHO"], "last_deed": "5001",
          "federal_liens": [{"document_id": "5005", "status": "released"}]},
         "NYC: federal lien status differs", "miss",
         "NYC: federal lien status differs")  # fmt: skip
    case("nyc-title-federal-lien-not-loaded", "title", {"bbl": lot(5)},
         {"owners": ["TESTOWNER ECHO"], "last_deed": "5001",
          "federal_liens": [{"document_id": "5099", "status": "open"}]},
         "NYC: federal lien not on parcel", "miss", "NYC: federal lien not on parcel")  # fmt: skip

    # lot 6: the latest deed is not loaded; lot 7: a deed with no grantee
    w.doc(ACRIS, "6001", "DEED", "2004-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER FOXTROT")], [nyc(6)])  # fmt: skip
    case("nyc-title-latest-deed-missing", "title", {"bbl": lot(6)},
         {"owners": ["TESTOWNER NEWBUYER"], "last_deed": "6009"},
         "NYC: latest deed not in chain", "miss", "NYC: latest deed not in chain")  # fmt: skip
    case("nyc-title-chain-owner-differs", "title", {"bbl": lot(6)},
         {"owners": ["TESTOWNER GOLF"], "last_deed": "6001"},
         "NYC: chain owners differ from latest deed", "miss",
         "NYC: chain owners differ from latest deed")  # fmt: skip
    w.doc(ACRIS, "7001", "DEED", "2006-01-01", [("grantor", "TESTOWNER OLDSELLER")], [nyc(7)])
    case("nyc-title-deed-no-grantee", "title", {"bbl": lot(7)},
         {"owners": ["TESTOWNER HOTEL"], "last_deed": "7001"},
         "NYC: deed loaded but chain names no owner", "miss",
         "NYC: deed loaded but chain names no owner")  # fmt: skip

    # lot 8: a release linked to a mortgage the records show still open
    w.doc(ACRIS, "8001", "DEED", "2007-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER INDIA")], [nyc(8)])  # fmt: skip
    w.doc(ACRIS, "8002", "MORTGAGE", "2007-01-01", [("borrower", "TESTOWNER INDIA"),
          ("lender", "TESTBANK ONE NA")], [nyc(8)], raw="MTGE")  # fmt: skip
    w.doc(ACRIS, "8003", "RELEASE", "2011-01-01", [("borrower", "TESTOWNER INDIA"),
          ("lender", "TESTBANK ONE NA")], [nyc(8)], raw="SAT")  # fmt: skip
    w.ref(ACRIS, "8003", "8002", "releases")
    case(
        "nyc-mortgage-open-shown-released",
        "mortgage",
        {"bbl": lot(8)},
        {"document_id": "8002", "status": "open"},
        "NYC: open mortgage shown released",
        "miss",
        "NYC: open mortgage shown released",
    )
    case("nyc-title-open-shown-released", "title", {"bbl": lot(8)},
         {"owners": ["TESTOWNER INDIA"], "last_deed": "8001",
          "mortgages": [{"document_id": "8002", "status": "open", "recorded": "2007-01-01"}]},
         "NYC: open mortgage shown released", "miss",
         "NYC: open mortgage shown released")  # fmt: skip
    case("nyc-lienorder-open-missing", "lien_order", {"bbl": lot(8)},
         {"order": [{"document_id": "8002", "kind": "MTGE"}]},
         "NYC: open encumbrance missing or shown released", "miss",
         "NYC: open encumbrance missing or shown released")  # fmt: skip
    case("nyc-title-mortgage-not-loaded", "title", {"bbl": lot(8)},
         {"owners": ["TESTOWNER INDIA"], "last_deed": "8001",
          "mortgages": [{"document_id": "8099", "status": "open", "recorded": "2009-01-01"}]},
         "NYC: mortgage not loaded on parcel", "miss",
         "NYC: mortgage not loaded on parcel")  # fmt: skip

    # lot 99 is not in the index at all
    case(
        "nyc-title-no-parcel",
        "title",
        {"bbl": lot(99)},
        {"owners": ["TESTOWNER JULIET"]},
        "NYC: parcel not in index",
        "miss",
        "NYC: parcel not in index",
    )
    case(
        "nyc-lienorder-no-parcel",
        "lien_order",
        {"bbl": lot(99)},
        {"order": []},
        "NYC: parcel not in index",
        "miss",
        "NYC: parcel not in index",
    )

    # Philadelphia: satisfactions name no mortgage, so the source links no release
    phl_zip = w.address(PHL_PARCELS, "1 BROAD TEST ST", "PHILADELPHIA", "PA", "19101")
    for n in range(1, 5):
        w.parcel(PHL_PARCELS, phl(n), f"TESTOWNER PHL{n}", "42101", situs=phl_zip)
    w.doc(RTT, "51000001", "DEED", "2005-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER KILO")], [phl(1)])  # fmt: skip
    w.doc(RTT, "51000002", "MORTGAGE", "2005-01-01", [("borrower", "TESTOWNER KILO"),
          ("lender", "TESTBANK NA")], [phl(1)])  # fmt: skip
    w.doc(RTT, "51000003", "RELEASE", "2010-01-01", [("lender", "TESTBANK NA"),
          ("borrower", "TESTOWNER KILO")], [phl(1)], raw="SATISFACTION OF MORTGAGE")  # fmt: skip
    w.doc(RTT, "51000004", "MORTGAGE", "2010-01-01", [("borrower", "TESTOWNER KILO"),
          ("lender", "TESTBANK NA")], [phl(1)])  # fmt: skip
    p1 = [{"document_id": "51000002", "status": "satisfied_by_name", "satisfied_by": "51000003",
           "recorded": "2005-01-01"},
          {"document_id": "51000004", "status": "open", "recorded": "2010-01-01"}]  # fmt: skip
    case("phl-title-payoff-by-name", "title", {"opa": opa(1)},
         {"owners": ["TESTOWNER KILO"], "last_deed": "51000001", "mortgages": p1},
         "fixed: PHL satisfaction that cites nothing closes the one loan it fits",
         "match")  # fmt: skip
    case(
        "phl-mortgage-payoff-on-parcel",
        "mortgage",
        {"opa": opa(1)},
        p1[0],
        "fixed: PHL satisfaction cites no mortgage, and it is on the parcel",
        "match",
    )
    case(
        "phl-mortgage-payoff-not-loaded",
        "mortgage",
        {"opa": opa(1)},
        {**p1[0], "satisfied_by": "51000099"},
        "fixed: PHL satisfaction the audit names is not loaded, and another on the parcel fits",
        "match",
    )
    case(
        "phl-mortgage-open",
        "mortgage",
        {"opa": opa(1)},
        p1[1],
        "control: an open Philadelphia mortgage",
        "match",
    )
    case("phl-mortgage-unclear", "mortgage", {"opa": opa(1)},
         {"document_id": "51000002", "status": "unclear"},
         "PHL: a payoff that fits several loans", "unverifiable")  # fmt: skip
    case("phl-mortgage-not-on-parcel", "mortgage", {"opa": opa(1)},
         {"document_id": "51000098", "status": "open"},
         "PHL: mortgage not on parcel", "miss", "PHL: mortgage not on parcel")  # fmt: skip
    case("phl-lienorder-payoff-by-name", "lien_order", {"opa": opa(1)},
         {"order": [{"document_id": "51000004", "kind": "MORTGAGE"}]},
         "fixed: PHL mortgage the records show satisfied leaves the stack", "match")  # fmt: skip
    # the payoff names the lender with two more words: that may be another company, so the loan is
    # left open as a doubt (no purchase on record to settle it)
    w.doc(RTT, "51000041", "MORTGAGE", "2006-01-01", [("borrower", "TESTOWNER MIKE"),
          ("lender", "TESTBANK NA")], [phl(4)])  # fmt: skip
    w.doc(RTT, "51000042", "RELEASE", "2012-01-01", [("lender", "TESTBANK CARD SERVICES NA"),
          ("borrower", "TESTOWNER MIKE")], [phl(4)], raw="SATISFACTION OF MORTGAGE")  # fmt: skip
    case("phl-mortgage-payoff-lender-spelled-apart", "mortgage", {"opa": opa(4)},
         {"document_id": "51000041", "status": "satisfied_by_name", "satisfied_by": "51000042",
          "recorded": "2006-01-01"},
         "PHL: the payoff names the lender another way", "unknown_had_data")  # fmt: skip
    # a land bank deed is mapped to OTHER, so the chain stops at the deed before it
    w.doc(RTT, "51000011", "DEED", "2001-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER LIMA")], [phl(2)])  # fmt: skip
    w.doc(RTT, "51000012", "OTHER", "2020-01-01", [("other", "TESTOWNER LIMA"),
          ("other", "TESTCITY LAND BANK")], [phl(2)], raw="DEED LAND BANK")  # fmt: skip
    case("phl-title-land-bank-deed", "title", {"opa": opa(2)},
         {"owners": ["TESTCITY LAND BANK"], "last_deed": "51000012",
          "last_deed_type": "DEED LAND BANK"},
         "PHL: latest deed not in chain (DEED LAND BANK)", "miss",
         "PHL: latest deed not in chain (DEED LAND BANK)")  # fmt: skip
    case("phl-title-latest-deed-missing", "title", {"opa": opa(2)},
         {"owners": ["TESTOWNER MIKE"], "last_deed": "51000019", "last_deed_type": "DEED"},
         "PHL: latest deed not in chain (DEED)", "miss",
         "PHL: latest deed not in chain (DEED)")  # fmt: skip
    # a sheriff's sale: the mortgage before it is still shown open (the survival question)
    w.doc(RTT, "51000021", "DEED", "2000-01-01", [("grantor", "TESTOWNER OLDSELLER"),
          ("grantee", "TESTOWNER NOVEMBER")], [phl(3)])  # fmt: skip
    w.doc(RTT, "51000022", "MORTGAGE", "2015-01-01", [("borrower", "TESTOWNER NOVEMBER"),
          ("lender", "TESTBANK NA")], [phl(3)])  # fmt: skip
    w.doc(RTT, "51000023", "DEED", "2021-01-01", [("grantor", "TESTSHERIFF OF CITY"),
          ("grantee", "TESTBUYER LLC")], [phl(3)], raw="DEED SHERIFF")  # fmt: skip
    case("phl-taxsale-sheriff-deed", "tax_sale", {"opa": opa(3)},
         {"owners": ["TESTBUYER LLC"], "last_deed": "51000023", "last_deed_recorded": "2021-01-01",
          "mortgages": [{"document_id": "51000022", "status": "open", "recorded": "2015-01-01"}]},
         "control: a sheriff's deed in the chain (mortgage survival asked, not scored)",
         "match")  # fmt: skip

    # judgments
    for uid, debtor in (("J1", "TESTOWNER OSCAR"), ("J2", "TESTOWNER PAPA"),
                        ("J3", "TESTOWNER QUEBEC")):  # fmt: skip
        w.doc(JUDGMENTS, uid, "JUDGMENT_LIEN", "2019-01-01", [("debtor", debtor),
              ("creditor", "TESTCREDITOR LLC")], [], amount=40000)  # fmt: skip
    w.doc(JUDGMENTS, "J2-SAT", "RELEASE", "2021-01-01", [("creditor", "TESTCREDITOR LLC")], [],
          raw="SATISFACTION OF JUDGMENT")  # fmt: skip
    w.doc(JUDGMENTS, "J3-SAT", "RELEASE", "2021-01-01", [("creditor", "TESTCREDITOR LLC")], [],
          raw="SATISFACTION OF JUDGMENT")  # fmt: skip
    w.ref(JUDGMENTS, "J3-SAT", "J3", "satisfies_judgment")
    case(
        "judgment-open",
        "judgment",
        {"instrument_uid": "J1"},
        {"status": "open"},
        "control: an open recorded judgment",
        "match",
    )
    case("judgment-paid-uncited", "judgment", {"instrument_uid": "J2"}, {"status": "satisfied"},
         "a paid judgment whose satisfaction cites nothing", "miss",
         "recorded judgment: satisfied but shown open")  # fmt: skip
    case(
        "judgment-paid-cited",
        "judgment",
        {"instrument_uid": "J3"},
        {"status": "satisfied"},
        "control: a satisfaction linked to its judgment",
        "match",
    )
    for wid, raw in (("W1", "TAX WARRANT"), ("W2", "TAX WARRANT"), ("W3", "TAX WARRANT"),
                     ("W4", "TAX WARRANT (satisfied)"), ("W5", "TAX WARRANT")):  # fmt: skip
        w.doc(WARRANTS, warrant_uid(wid), "TAX_LIEN_STATE", "2018-01-01",
              [("debtor", f"TESTOWNER WARRANT{wid}")], [], raw=raw, amount=9000)  # fmt: skip
    case(
        "nys-warrant-open",
        "judgment",
        {"warrant_id": "W1"},
        {"status": "open"},
        "control: an open NYS tax warrant",
        "match",
    )
    case("nys-warrant-vacated", "judgment", {"warrant_id": "W2"}, {"status": "vacated"},
         "NYS warrant: vacated but shown open (date not read)", "miss",
         "NYS warrant: vacated but shown open (date not read)")  # fmt: skip
    case("nys-warrant-expired", "judgment", {"warrant_id": "W3"}, {"status": "expired"},
         "NYS warrant: expired but shown open (date not read)", "miss",
         "NYS warrant: expired but shown open (date not read)")  # fmt: skip
    case(
        "nys-warrant-satisfied",
        "judgment",
        {"warrant_id": "W4"},
        {"status": "satisfied"},
        "control: a satisfied NYS warrant",
        "match",
    )
    case("nys-warrant-satisfied-not-read", "judgment", {"warrant_id": "W5"},
         {"status": "satisfied"}, "NYS warrant: satisfied but shown open", "miss",
         "NYS warrant: satisfied but shown open")  # fmt: skip
    w.doc(OATH, oath_uid("T2"), "JUDGMENT_LIEN", "2020-01-01",
          [("debtor", "TESTOWNER OATHPAID")], [], raw="OATH DEFAULT", amount=2500)  # fmt: skip
    case(
        "oath-not-loaded",
        "judgment",
        {"oath_ticket": "T1"},
        {"status": "open"},
        "OATH judgment: record not loaded",
        "miss",
        "OATH judgment: record not loaded",
    )
    case("oath-paid-stale-copy", "judgment", {"oath_ticket": "T2"}, {"status": "paid"},
         "OATH judgment: paid now, but the loaded copy still shows a balance", "miss",
         "OATH judgment: paid now, but the loaded copy still shows a balance (it predates the "
         "payment)")  # fmt: skip

    # identity: a debtor record against an owner record of the same name
    same = w.address(JUDGMENTS, "5 OAK TEST ST", "TESTVILLE", "NY", "12001")
    w.address(NYC_PARCELS, "5 OAK TEST ST", "TESTVILLE", "NY", "12001")
    zip_only = w.address(JUDGMENTS, "77 ELM TEST ST", "TESTVILLE", "NY", "12001")
    far = w.address(JUDGMENTS, "3 PINE TEST ST", "FARVILLE", "NY", "14999")
    unit = w.address(JUDGMENTS, "1 MAIN TEST ST APT 2", "NEW YORK", "NY", "10001")
    lot_zip = w.address(JUDGMENTS, "40 OTHER TEST ST", "NEW YORK", "NY", "10001")

    def pair(name: str, debtor_addr: str, owner_mail: str | None, n: int) -> tuple[str, str]:
        d = w.party(JUDGMENTS, name, "debtor", debtor_addr)
        w.doc(JUDGMENTS, f"ID-{n}", "JUDGMENT_LIEN", "2022-01-01", [], [], amount=30000)
        w.rows(JUDGMENTS, "instrument_party").append(
            {"instrument_uid": f"ID-{n}", "party_id": d, "role": "debtor"}
        )
        puid = nyc(20 + n)
        o = w.parcel(NYC_PARCELS, puid, name, "36061", situs=nyc_zip, mailing=owner_mail)
        return f"{JUDGMENTS}:{d}", f"{NYC_PARCELS}:{o}"

    d, o = pair("TESTOWNER ROMEO SAME", same, same, 1)
    case("identity-same-address", "identity", {"debtor_ref": d, "owner_ref": o},
         {"verdict": "same_address", "basis": "mailing"},
         "control: same name, same address", "match")  # fmt: skip
    d, o = pair("TESTOWNER SIERRA ZIP", zip_only, same, 2)
    case("identity-same-zip", "identity", {"debtor_ref": d, "owner_ref": o},
         {"verdict": "zip_only", "basis": "mailing"},
         "control: same name and ZIP", "match")  # fmt: skip
    d, o = pair("TESTOWNER TANGO FAR", far, same, 3)
    case("identity-name-only", "identity", {"debtor_ref": d, "owner_ref": o},
         {"verdict": "no_link"}, "control: same name only", "match")  # fmt: skip
    d, o = pair("TESTOWNER UNIFORM UNIT", unit, None, 4)
    case("identity-unit-form", "identity", {"debtor_ref": d, "owner_ref": o},
         {"verdict": "same_address", "basis": "lot"},
         "the debtor's address is the parcel's property address, graded C (address ids differ)",
         "miss",
         "the debtor's address is the parcel's property address, graded C: name_address "
         "compares address ids, which differ for the same street (unit, city or house-number "
         "form)")  # fmt: skip
    d, o = pair("TESTOWNER VICTOR LOTZIP", lot_zip, None, 5)
    case("identity-parcel-zip", "identity", {"debtor_ref": d, "owner_ref": o},
         {"verdict": "zip_only", "basis": "lot"},
         "the debtor's ZIP is the parcel's ZIP, graded C (owner records carry no mailing ZIP)",
         "miss",
         "the debtor's ZIP is the parcel's ZIP, graded C: name_zip compares the owner's mailing "
         "ZIP only (NYC owner records carry none)")  # fmt: skip
    d, o = pair("TESTOWNER WHISKEY DEED", zip_only, None, 6)
    case("identity-deed-address", "identity", {"debtor_ref": d, "owner_ref": o},
         {"verdict": "same_address", "basis": "deed"},
         "the debtor's address is the owner's own on a deed to the lot, graded C", "miss",
         "the debtor's address or ZIP is the owner's own on a deed to the lot, graded C: deed "
         "party addresses are not compared")  # fmt: skip

    # lots 30 and 31: liens the stack takes from outside the recorded documents
    for n in (30, 31):
        w.parcel(NYC_PARCELS, nyc(n), f"TESTOWNER LOT{n}", "36061", situs=nyc_zip)
        w.doc(ACRIS, f"{n}01", "MORTGAGE", "2015-01-01", [("borrower", f"TESTOWNER LOT{n}"),
              ("lender", "TESTBANK ONE NA")], [nyc(n)], raw="MTGE")  # fmt: skip
    for uid, cycle, month in (("LS-1", "90 Day Notice", "2024-02-01"),
                              ("LS-2", "30 Day Notice", "2024-04-01")):  # fmt: skip
        w.doc(LIEN_SALE, uid, "TAX_LIEN_STATE", month, [], [nyc(30)], raw=cycle)
    case("nyc-lienorder-lien-sale-notices", "lien_order", {"bbl": lot(30)},
         {"order": [{"document_id": "3001", "kind": "MTGE"}]},
         "NYC: one unpaid tax listed once per tax lien sale notice", "miss",
         "NYC: one unpaid tax is listed as an open lien once per tax lien sale notice "
         "(90/60/30/10-day, final), and nothing closes them")  # fmt: skip
    w.doc(DOF_CHARGES, "DOF-1", "TAX_LIEN_STATE", "2026-11-15", [], [nyc(31)],
          raw="NYC DOF past-due property tax (snapshot 2026-11-15)")  # fmt: skip
    case(
        "nyc-lienorder-charges-snapshot",
        "lien_order",
        {"bbl": lot(31)},
        {"order": [{"document_id": "3101", "kind": "MTGE"}]},
        "NYC: a lien from a charges snapshot, outside the recorded truth",
        "unverifiable",
    )

    # lot 40: the same two notices as the source writes them since its version 2, one debt
    w.parcel(NYC_PARCELS, nyc(40), "TESTOWNER LOT40", "36061", situs=nyc_zip)
    w.doc(ACRIS, "LOT40-M", "MORTGAGE", "2015-01-01", [("borrower", "TESTOWNER LOT40"),
          ("lender", "TESTBANK ONE NA")], [nyc(40)], raw="MTGE")  # fmt: skip
    w.doc(LIEN_SALE, "2024-40", "TAX_LIEN_STATE", "2024-02-01", [], [nyc(40)], raw="30 Day Notice")
    case(
        "nyc-lienorder-lien-sale-one-debt",
        "lien_order",
        {"bbl": lot(40)},
        {"order": [{"document_id": "LOT40-M", "kind": "MTGE"}]},
        "NYC: one unpaid tax listed once, outside the recorded truth",
        "unverifiable",
    )

    # lot 32: a sold tax lien as the ACRIS reload loads it (TLS a tax lien, DTL a partial
    # release of its own lot), discharged by its DTL
    w.parcel(NYC_PARCELS, nyc(32), "TESTOWNER LOT32", "36061", situs=nyc_zip)
    w.doc(ACRIS, "3201", "MORTGAGE", "2015-01-01", [("borrower", "TESTOWNER LOT32"),
          ("lender", "TESTBANK ONE NA")], [nyc(32)], raw="MTGE")  # fmt: skip
    w.doc(ACRIS, "3202", "TAX_LIEN_STATE", "2018-06-01", [("other", "TESTCITY OF NEW YORK"),
          ("lienholder", "TESTLIEN TRUST 2018")], [nyc(32)], raw="TLS")  # fmt: skip
    w.doc(ACRIS, "3203", "PARTIAL_RELEASE", "2020-01-01", [("other", "TESTLIEN TRUST 2018")],
          [nyc(32)], raw="DTL")  # fmt: skip
    w.ref(ACRIS, "3203", "3202", "partial_release")
    case("nyc-lienorder-tls-discharged", "lien_order", {"bbl": lot(32)},
         {"order": [{"document_id": "3201", "kind": "MTGE"}]},
         "fixed: NYC sold tax lien its DTL discharged on the lot leaves the stack",
         "match")  # fmt: skip

    # identity of a company: its active entity and the person named for service of process
    firm = "TESTOWNER XRAY HOLDINGS LLC"
    agent = w.party(SOS, "TESTOWNER YANKEE AGENT")
    w.rows(SOS, "business").append({"sos_id": "9000001", "name": firm, "org_form": "LLC",
                                    "status": "ACTIVE", "formed_on": "2015-01-01"})  # fmt: skip
    w.rows(SOS, "business_role").append({"sos_id": "9000001", "party_id": agent,
                                         "role": "process", "title": None})  # fmt: skip
    case("identity-llc-process", "identity", {"llc": firm},
         {"found_active": True, "dos_ids": ["9000001"], "names": [firm],
          "process_names": ["TESTOWNER YANKEE AGENT"]},
         "control: the active entity and its process name", "match")  # fmt: skip
    # an owner with no active entity of its name, tied to one whose legal form differs
    w.rows(SOS, "business").append({"sos_id": "9000002", "name": "TESTOWNER ZULU REALTY INC",
                                    "org_form": "CORP", "status": "ACTIVE",
                                    "formed_on": "2016-01-01"})  # fmt: skip
    case("identity-llc-other-form", "identity", {"llc": "TESTOWNER ZULU REALTY LLC"},
         {"found_active": False, "dos_ids": [], "names": []},
         "owner tied to a differently named entity (another legal form)", "miss",
         "owner tied to a differently named entity (the name key drops the legal form and "
         "numerals like II) when no active entity has its name")  # fmt: skip

    # bankruptcy: cases and the outcome dates the feed states
    def bk(docket: str, filed: str, closed: str | None, chapter: str = "7",
           dismissed: str | None = None, discharged: str | None = None) -> None:  # fmt: skip
        uid = bk_case_uid("nysb", docket)
        w.rows(BK, "court_case").append(
            {
                "case_uid": uid,
                "court_id": "nysb",
                "case_number_raw": docket,
                "case_type": "bankruptcy",
                "filed_on": filed,
                "closed_on": closed,
            }
        )
        if dismissed or discharged:
            w.rows(BK, "bankruptcy").append(
                {
                    "case_uid": uid,
                    "chapter": chapter,
                    "petition_on": filed,
                    "dismissed_on": dismissed,
                    "discharge_on": discharged,
                }
            )

    bk("1-20-10001", "2020-01-02", "2020-09-01", dismissed="2020-08-01")
    bk("1-20-10002", "2020-01-02", "2020-09-01")
    bk("1-20-10003", "2020-01-02", "2020-09-01", discharged="2020-08-20")
    bk("1-20-10004", "2020-01-02", None)
    bk("1-20-10005", "2020-02-02", "2020-09-01")
    dismissed = {"filed": "2020-01-02", "terminated": "2020-09-01", "chapter": "7",
                 "date_debtor_dismissed": "2020-08-01"}  # fmt: skip
    closed = {"filed": "2020-01-02", "terminated": "2020-09-01", "chapter": "7"}
    case("bk-dismissal-stated", "bankruptcy", {"court": "nysb", "docket_number": "1-20-10001"},
         dismissed, "control: the feed states the dismissal", "match")  # fmt: skip
    case("bk-dismissal-not-stated", "bankruptcy",
         {"court": "nysb", "docket_number": "1-20-10002"}, dismissed,
         "dismissed case shown only as closed (no dismissal in source)", "unknown")  # fmt: skip
    case("bk-dismissal-shown-discharged", "bankruptcy",
         {"court": "nysb", "docket_number": "1-20-10003"}, dismissed,
         "dismissed case shown as discharged", "miss",
         "dismissed case shown as discharged")  # fmt: skip
    case("bk-closed-no-outcome", "bankruptcy", {"court": "nysb", "docket_number": "1-20-10002"},
         closed, "discharge not knowable: closed case, no discharge in source",
         "unverifiable")  # fmt: skip
    case("bk-open", "bankruptcy", {"court": "nysb", "docket_number": "1-20-10004"},
         {"filed": "2020-01-02", "terminated": None, "chapter": "13"},
         "control: an open case", "match")  # fmt: skip
    case("bk-filed-date-differs", "bankruptcy", {"court": "nysb", "docket_number": "1-20-10005"},
         {"filed": "2020-01-03", "terminated": None, "chapter": "13"},
         "filed date differs", "miss", "filed date differs",
         "terminated date differs (open vs closed)")  # fmt: skip
    case(
        "bk-not-loaded",
        "bankruptcy",
        {"court": "nysb", "docket_number": "1-20-19999"},
        closed,
        "bankruptcy case not loaded",
        "miss",
        "bankruptcy case not loaded",
    )

    # do we have data here: a county with recorded mortgages, one with parcels only, one empty
    w.parcel(NO_RECORDER, "39001-0001", "TESTOWNER XRAY", "39001")
    case("coverage-recorder", "coverage", {"fips": "36061"}, {"recorder_data": True},
         "control: a county whose recorder data is loaded", "match")  # fmt: skip
    case("coverage-parcels-only", "coverage", {"fips": "39001"}, {"recorder_data": False},
         "a county with parcels and no recorded mortgages", "match")  # fmt: skip
    case("coverage-no-data", "coverage", {"fips": "48999"}, {"recorder_data": False},
         "a county with no data at all", "match")  # fmt: skip
    case("coverage-not-answered", "coverage", {"fips": "36005"}, {},
         "the record does not say", "unverifiable")  # fmt: skip
    return w, cases
