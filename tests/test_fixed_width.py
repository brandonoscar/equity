"""The shared fixed-width cutter gives what each adapter's own reader gave before it."""

from __future__ import annotations

import random

from equity.adapters import fixed_width as fw
from equity.adapters.person_lists import fixed_rows
from equity.adapters.tn import hamilton_delinquent
from equity.adapters.tx import dallas_trw, tarrant_taxroll, travis_cad
from equity.adapters.voter_files import iter_fixed_rows

ALPHABET = "AB 12-,."


def _lines(width: int, n: int = 60) -> list[str]:
    rnd = random.Random(width)  # noqa: S311  (test data, not secrets)
    return [
        "".join(rnd.choice(ALPHABET) for _ in range(rnd.randint(0, width + 5))) for _ in range(n)
    ]


def test_column_converters() -> None:
    assert fw.inclusive((("a", 1, 3), ("b", 4, 4))) == (("a", 0, 3), ("b", 3, 4))
    assert fw.lengths((("a", 1, 3), ("b", 4, 2))) == (("a", 0, 3), ("b", 3, 5))
    assert fw.widths([("a", 3), ("b", 2)]) == (("a", 0, 3), ("b", 3, 5))
    assert fw.widths([]) == ()


def test_cut_strips_and_runs_short() -> None:
    cols = fw.widths([("a", 3), ("b", 4), ("c", 2)])
    assert fw.cut(" x  yz", cols) == {"a": "x", "b": "yz", "c": ""}
    assert list(fw.rows(["abc\r\n", "   \n", "", "de"], fw.widths([("a", 2)]))) == [
        {"a": "ab"}, {"a": "de"}]  # fmt: skip


def _tarrant(spec: tarrant_taxroll.Spec):  # type: ignore[no-untyped-def]
    return lambda line: tarrant_taxroll._slice(line, spec)


def test_one_based_inclusive_readers_unchanged() -> None:
    cases = [
        (tarrant_taxroll.MASTER, _tarrant(tarrant_taxroll.MASTER)),
        (tarrant_taxroll.REC, _tarrant(tarrant_taxroll.REC)),
        (dallas_trw.FIELDS, dallas_trw.parse_record),
        (travis_cad.PROP, travis_cad.parse_prop),
    ]
    for spec, read in cases:
        end = max(b for _, _, b in spec)
        for line in _lines(end):
            assert read(line) == {name: line[a - 1 : b].strip() for name, a, b in spec}


def test_start_length_reader_unchanged() -> None:
    spec = hamilton_delinquent.FIELDS
    for line in _lines(max(a + n for _, a, n in spec)):
        want = {name: line[a - 1 : a - 1 + n].strip() for name, a, n in spec}
        assert hamilton_delinquent.parse_record(line) == want


def _old_fixed_rows(lines: list[str], fixed: list[tuple[str, int]]) -> list[dict[str, str]]:
    out = []
    for line in lines:
        line = line.rstrip("\r\n")
        if not line.strip():
            continue
        row, pos = {}, 0
        for name, width in fixed:
            row[name] = line[pos : pos + width].strip()
            pos += width
        out.append(row)
    return out


def test_widths_and_zero_based_readers_unchanged() -> None:
    fixed = [("last", 7), ("first", 5), ("zip", 5)]
    lines = [x + "\r\n" for x in _lines(17)] + ["   ", ""]
    assert fixed_rows(lines, fixed) == _old_fixed_rows(lines, fixed)
    spec = (("last", 0, 7), ("first", 7, 12), ("zip", 12, 17))
    assert list(iter_fixed_rows(lines, spec)) == _old_fixed_rows(lines, fixed)
