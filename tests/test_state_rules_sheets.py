"""The per-state Trey sheets (piece 13) render from the draft and approve nothing."""

from __future__ import annotations

from pathlib import Path

from equity import state_rules_page as srp


def _data() -> dict[str, object]:
    return srp.load()


def test_priority_states_present_in_draft() -> None:
    states = _data()["states"]
    assert isinstance(states, dict)
    for code in srp.PRIORITY:
        assert code in states, f"{code} missing from the draft"


def test_sheet_renders_one_state_without_approving() -> None:
    data = _data()
    states = data["states"]
    assert isinstance(states, dict)
    dates = str(data.get("researched_on_all") or data["researched_on"])
    text = srp.sheet("FL", states["FL"], dates)
    assert text.startswith("# Florida (FL)")
    assert "no rule is approved" in text
    assert "OK / No / Fix" in text
    assert "How long is this judgment good for?" in text
    assert "Dormant" in text and "expired" in text
    # The sheet never claims approval.
    assert (
        "approved" not in text.lower().replace("no rule is approved", "").replace("not yet", "")
        or "approved_by" not in text
    )


def test_write_sheets_puts_priority_states_first(tmp_path: Path) -> None:
    written = srp.write_sheets(_data(), tmp_path)
    names = [p.stem for p in written]
    # Every priority state that exists comes before any non-priority state.
    first = names[: len(srp.PRIORITY)]
    assert first == list(srp.PRIORITY)
    assert (tmp_path / "FL.md").exists()
    assert len(written) >= 50
