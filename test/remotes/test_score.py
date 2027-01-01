"""The scoring of the remotes, without the chip and without the collection. Run with pytest."""

import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import captures  # noqa: E402
from score import score  # noqa: E402

A, B, R = ('NEC', 0xFF00, 0x15), ('NEC', 0xFF00, 0x16), ('RC5', 5, 7)


@pytest.mark.parametrize('irmp, chip, verdict', [
    ([A, A], [[A, None], []], 'right'),                     # a repeat code is no message
    ([A, B], [[A, B], []], 'right'),
    ([A, B], [[B, A], []], 'silent'),                       # both, but in another order
    ([A, B], [[A], []], 'silent'),
    ([A], [['timing error'], []], 'silent'),
    ([A], [[B], []], 'wrong'),
    ([A], [[A, B], []], 'wrong'),
    ([A], [[A], [R]], 'ghost'),
    ([A], [[], [R]], 'silent'),
    ([('JVC', 1, 2)], [['timing error'], []], 'neither'),
    ([('JVC', 1, 2)], [[], [R]], 'chip alone'),
    ([], [[], []], 'neither'),
])
def test_score(irmp, chip, verdict):
    assert score([(*m, False) for m in irmp], chip)[0] == verdict


def test_the_line():
    """A mark is 0. A long pause is cut, and the line is idle at the end whether the recording ends with a mark or not."""
    idle = (1, captures.IDLE)
    assert captures.edges([9000, 4500, 560]) == [(0, 9000), (1, 4500), (0, 560), idle]
    assert captures.edges([9000, 4500, 560, 99000, 560, 20]) == [(0, 9000), (1, 4500), (0, 560), (1, 30000), (0, 560), idle]


def test_the_page_is_not_stale():
    if os.path.exists(os.path.join(HERE, 'results.json')):
        subprocess.run([sys.executable, os.path.join(HERE, 'run.py'), '--check'], check=True)
