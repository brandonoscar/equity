"""config/scoring_rubric.yaml is applied by hand (the score-rubric skill), so no program would
notice if it stopped being valid YAML. It did once: `parcels[].x` unquoted inside `{...}`."""

from __future__ import annotations

import re

import yaml

from equity.config import CONFIG_DIR

PATH = CONFIG_DIR / "scoring_rubric.yaml"


def test_the_rubric_parses_and_keeps_every_line_of_its_text() -> None:
    text = PATH.read_text()
    rubric = yaml.safe_load(text)
    assert set(rubric) == {
        "schema_version", "version", "status", "approved_by", "approved_on", "purpose", "gates",
        "factors", "deductions", "tiers", "confidence",
    }  # fmt: skip
    assert rubric["status"] in ("draft", "approved")

    # Every points value and every deduction in the text is in the parsed rubric, in order.
    bands = [b["points"] for f in rubric["factors"].values() for b in f["bands"]]
    taken = [d["points"] for d in rubric["deductions"]]
    assert bands + taken == [int(n) for n in re.findall(r"\bpoints: (-?\d+)", text)]
    assert sum(f["max"] for f in rubric["factors"].values()) == 100
    for d in rubric["deductions"]:
        assert set(d) - {"cap"} == {"id", "reads", "points", "note"}
        assert re.fullmatch(r"(parcels|cases)\[\]\.\w+", d["reads"]), d["id"]
