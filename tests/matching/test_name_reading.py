"""Reading owner names from stored raw strings: co-owners, multi-word surnames, company
forms and each source's word order (equity.matching.names, name_order, orgs)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from equity.matching.name_order import (
    ORDER_MIN_NAMES,
    measure_order,
    source_order,
    surname,
    surname_span,
)
from equity.matching.names import (
    first_names,
    is_company,
    owner_name_variants,
    vesting_form,
)
from equity.matching.orgs import classify, company_form, join_spaced_forms

CASES = Path(__file__).parent / "data" / "name_reading_cases.yaml"


def _score(doc: dict) -> tuple[int, list[str]]:
    wrong = []
    for c in doc["cases"]:
        got = owner_name_variants(c["raw"], c.get("order"))
        ok = ({n for n, _ in got} == set(c["people"]) and all(k == c["kind"] for _, k in got)
              and is_company(c["raw"]) == c["company"])  # fmt: skip
        if not ok:
            wrong.append(f"{c['why']}: {c['raw']!r} -> {got}")
    return len(doc["cases"]) - len(wrong), wrong


def test_labelled_names_score_at_least_the_floor() -> None:
    doc = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    right, wrong = _score(doc)
    assert len(doc["cases"]) >= 300
    assert right / len(doc["cases"]) >= doc["floor"], "\n".join(wrong)


def test_floor_never_falls() -> None:
    """Against main's copy, when this checkout has main and main has the file."""
    root = CASES.parents[3]
    rel = CASES.relative_to(root).as_posix()
    for ref in ("origin/main", "main"):
        shown = subprocess.run(["git", "show", f"{ref}:{rel}"], capture_output=True, text=True,  # noqa: S603,S607
                               cwd=root, check=False)  # fmt: skip
        if shown.returncode == 0:
            before = yaml.safe_load(shown.stdout)["floor"]
            assert yaml.safe_load(CASES.read_text(encoding="utf-8"))["floor"] >= before
            return
    pytest.skip("main has no copy of the labelled names to compare the floor with")


def test_van_dyke_and_x_llc() -> None:
    # the two misreadings this was built for
    assert owner_name_variants("VAN DYKE JOHN & MARY") == [
        ("VAN DYKE JOHN", "joint"), ("VAN DYKE MARY", "joint")]  # fmt: skip
    assert owner_name_variants("X L L C") == [] and is_company("X L L C")
    assert company_form("X L L C") == "LLC"


def test_surname_span() -> None:
    assert surname(["VAN", "DER", "BERG", "ANNA"], "last_first") == ["VAN", "DER", "BERG"]
    assert surname(["ANNA", "VAN", "DER", "BERG"], "first_last") == ["VAN", "DER", "BERG"]
    assert surname(["O", "BRIEN", "PAT"], "last_first") == ["O", "BRIEN"]
    assert surname(["MARY", "D", "SMITH"], "first_last") == ["SMITH"]  # D: an initial
    assert surname(["LE", "ANH"], "last_first") == ["LE"]  # no given name would be left
    assert surname(["DE", "LA"], "last_first") == ["DE"]
    assert surname(["JOHN", "SMITH", "K"], "first_last") == ["SMITH"]  # an initial is no surname
    assert surname_span(["JR"], "last_first") == (0, 0)


def test_measure_order() -> None:
    fn = {"JOHN", "MARY"}
    last_first = ["ZORVAN JOHN", "QUELLIN MARY"] * (ORDER_MIN_NAMES // 2)
    assert measure_order(last_first, fn)[0] == "last_first"
    assert measure_order([n.split()[1] + " " + n.split()[0] for n in last_first], fn)[0] == (
        "first_last")  # fmt: skip
    mixed = last_first + ["JOHN ZORVAN"] * ORDER_MIN_NAMES
    order, counts = measure_order(mixed, fn)
    assert order is None and counts["names"] == 2 * ORDER_MIN_NAMES
    assert measure_order(last_first[:10], fn)[0] is None  # too few names to call
    # both words first names, or three words: not counted
    assert measure_order(["JOHN MARY", "ZORVAN JOHN A"] * 500, fn)[1]["names"] == 0


def test_source_order_config(tmp_path: Path) -> None:
    assert source_order(None) is None and source_order("no.such.source") is None
    bad = tmp_path / "o.yaml"
    bad.write_text("sources:\n  x.y.z: {order: sideways}\n")
    with pytest.raises(ValueError, match="order must be one of"):
        source_order("x.y.z", bad)
    good = tmp_path / "g.yaml"
    good.write_text("sources:\n  x.y.z: {order: first_last, names: 900}\n")
    assert source_order("x.y.z", good) == "first_last"


def test_checked_in_orders_are_valid() -> None:
    doc = yaml.safe_load((Path(__file__).parents[2] / "config" / "name_order.yaml").read_text())
    for sid, row in doc["sources"].items():
        assert row["order"] in ("last_first", "first_last"), sid
        assert row["names"] >= ORDER_MIN_NAMES, sid
        assert source_order(sid) == row["order"]


def test_company_forms() -> None:
    assert join_spaced_forms("SMITH L L C") == "SMITH LLC"
    assert join_spaced_forms("A B C L L C") == "A B C LLC"
    assert join_spaced_forms("SMITH J L P") == "SMITH J L P"  # two initials stay
    assert company_form("SMITH & JONES P.A. TR") == "PA"  # a firm as trustee is a firm
    assert company_form("SMITH JOHN L CO TR") is None  # a co-trustee is a person
    assert company_form("SMITH TITLE COMPANY TR") == "CO"
    assert company_form("SMITH LTD LIABILITY CO") == "LLC"
    assert company_form("SMITH JOHN L C") is None and company_form("JOHN SMITH") is None


def test_load_time_readings_unchanged() -> None:
    """classify and vesting_form run at load time (adapters, ingest): what they store must
    not change, so the stored party_kind and tenancy_form mean one thing for every load."""
    assert classify("SMITH L L C").party_kind == "unknown"
    assert vesting_form("SMITH L L C") == "unknown"
    assert vesting_form("SMITH LLC") == "company"
    assert vesting_form("SMITH JOHN/EST") == "estate"


def test_first_names_leave_out_surnames() -> None:
    fn = first_names()
    assert "JOHN" in fn and "WILLIAMS" not in fn and "JACKSON" not in fn


def test_read_org_gives_classify_shape() -> None:
    from equity.matching.orgs import read_org

    assert read_org("SMITH L L C") == classify("SMITH LLC")
    assert read_org("SMITH & JONES P.A. TR").org_name_norm == "SMITH & JONES"
    assert read_org("SMITH LTD LIABILITY CO").org_form == "LLC"
    assert read_org("JOHN SMITH") == classify("JOHN SMITH")
