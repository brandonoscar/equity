"""Suppression lists at every export, and source-use tags. Names are made up."""

from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import pytest

from equity import suppression
from equity.suppression import Suppression, export_csv, load, name_keys, source_tags


def _lists(tmp_path: Path, rows: dict[str, list[str]]) -> Path:
    folder = tmp_path / "suppression"
    folder.mkdir()
    for kind, names in rows.items():
        with (folder / f"{kind}.csv").open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["name", "zip5", "reason"])
            w.writerows([[n, "", "test"] for n in names])
    return folder


def test_name_keys_ignore_order_punctuation_and_initials() -> None:
    assert name_keys("Smith, John A.") == {"A JOHN SMITH", "JOHN SMITH"}
    assert name_keys("JOHN SMITH") == {"JOHN SMITH"}
    assert name_keys("  ") == frozenset() and name_keys(None) == frozenset()


def test_sql_keys_agree_with_python() -> None:
    con = duckdb.connect()
    con.execute(suppression.KEY_SQL)
    for raw in ("Smith, John A.", "O'BRIEN  MARY", "de la Cruz, J", "X"):
        row = con.execute("SELECT sup_key(?), sup_key_short(?)", [raw, raw]).fetchone()
        assert row is not None
        assert {k for k in row if k} == set(name_keys(raw)), raw


def test_load(tmp_path: Path) -> None:
    assert load(tmp_path / "missing") is None  # no folder: not checked
    folder = _lists(tmp_path, {"protected_person": ["JANE DOE", " "]})
    sup = load(folder)
    assert sup is not None and sup.names["protected_person"] == ("JANE DOE",)
    assert sup.names["do_not_contact"] == () and sup.total == 1
    (folder / "do_not_contact.csv").write_text("person\nX\n")
    with pytest.raises(ValueError, match="name"):
        load(folder)


def test_export_drops_listed_names_from_every_name_column(tmp_path: Path) -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM (VALUES "
                "('DOE JANE Q', 'ACME LLC', 1), ('ROE RICHARD', 'DOE, JANE', 2), "
                "('POE EDGAR', 'BOE BETTY', 3)) t(debtor_name, owner_name, n)")  # fmt: skip
    sup = Suppression({"protected_person": ("Jane Doe",), "do_not_contact": (),
                       "deletion_request": ()})  # fmt: skip
    out = tmp_path / "x.csv"
    assert export_csv(con, "SELECT * FROM t", out, sup) == {
        "suppression_checked": True,
        "suppressed": 2,
    }
    with out.open() as fh:
        assert [r["n"] for r in csv.DictReader(fh)] == ["3"]
    # Not checked: written as is.
    assert export_csv(con, "SELECT * FROM t", out, None) == {
        "suppression_checked": False,
        "suppressed": 0,
    }
    with out.open() as fh:
        assert len(list(csv.DictReader(fh))) == 3


def test_export_reads_the_private_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = _lists(tmp_path, {"deletion_request": ["edgar poe"]})
    monkeypatch.setattr(suppression, "SUPPRESSION_DIR", folder)
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT 'POE EDGAR' AS subject, 1 AS n")
    res = export_csv(con, "SELECT * FROM t", tmp_path / "y.csv")
    assert res == {"suppression_checked": True, "suppressed": 1}


def test_source_tags(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text(
        "source_id: xx.a.list\nterms: {use_restrictions: [no_mailing_list]}\n"
    )
    (tmp_path / "b.yaml").write_text("source_id: xx.b.list\nuse_restrictions: [no_resale]\n")
    (tmp_path / "c.yaml").write_text("source_id: xx.c.list\n")
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "d.yaml").write_text("source_id: xx.d\nuse_restrictions: [x]\n")
    tags = source_tags(tmp_path, ["oh.sos.voter_file", "xx.c.list"])
    assert tags["xx.a.list"] == {"no_mailing_list"} and tags["xx.b.list"] == {"no_resale"}
    assert tags["oh.sos.voter_file"] == {"voter_derived"}
    assert "xx.c.list" not in tags and "xx.d" not in tags
    # Code-defined configs count too (Indiana sales disclosures).
    assert "no_commercial_name_address_lists" in tags["in.dlgf.sales_disclosures"]


def test_shipped_tags_include_action_tags() -> None:
    """Some loaded sources carry tags that bar action; the gate must see them."""
    tags = source_tags()
    assert any(t & suppression.ACTION_TAGS for t in tags.values())


def test_every_registered_voter_file_is_voter_derived_and_blocks_action() -> None:
    """Voter files (to-do item 19) carry voter_derived wherever their records go; the gate
    treats that tag as barring action (use_restricted)."""
    import re

    import equity.adapters.voter_files as vf
    from equity.adapters.registry import REGISTRY

    # Every voter adapter class, registered (downloads) or not (deliveries read from disk).
    text = Path(vf.__file__).read_text(encoding="utf-8")
    voter = re.findall(r'source_id: ClassVar\[str\] = "([a-z0-9_.]+)"', text)
    assert len(voter) >= 11 and all(s.endswith(".voter_file") for s in voter)
    tags = source_tags(source_ids=[*voter, *(c.source_id for c in REGISTRY)])
    assert all("voter_derived" in tags[s] for s in voter)
    assert "voter_derived" in suppression.ACTION_TAGS
    assert suppression.tags_for("wi.wec.voter_file", {}) == {"voter_derived"}
