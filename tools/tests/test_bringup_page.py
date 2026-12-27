"""bringup/README.md against what a virtual board with broken pins showed (board/check.py)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_page_explains_a_board_that_finds_no_project():
    """A stuck UI or UO pin stops the board before the self-test, with an error that names no pin."""
    rows = [row for row in (ROOT / 'bringup' / 'README.md').read_text(encoding='utf-8').splitlines()
            if row.startswith("| `AttributeError: What is 'tt_um_")]
    assert len(rows) == 1
    assert 'UI' in rows[0] and 'UO' in rows[0]
