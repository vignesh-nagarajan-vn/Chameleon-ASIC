"""formal/timing: the proof holds, is tight, and can fail."""
from pathlib import Path
import random
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'formal' / 'timing'))
import eth10_rx as proof  # noqa: E402


@pytest.mark.parametrize('ppm', (0, 100, 200))
def test_bound_is_proved_and_tight(ppm):
    assert proof.prove(proof.bound(ppm), ppm) == (True, 18)
    assert not proof.prove(proof.bound(ppm) + 1, ppm)[0]


@pytest.mark.parametrize('skew', [0, 1200, 6000, -3000])
def test_a_pin_that_is_slower_one_way_takes_half_the_difference(skew):
    left = proof.bound(100) - abs(skew) // 2
    assert proof.prove(left, 100, skew=skew)[0]
    assert not proof.prove(left + 1, 100, skew=skew)[0]


def received(ldiv, ppm, bits, phase):
    """A frame without jitter through the same receiver, clock by clock."""
    receiver = proof.Receiver(ldiv)
    lane, half = receiver.lane, 3 * (1 + ppm * 1e-6)
    line = [h for b in bits for h in (1 - b, b)]
    clock = 0
    for k, level in enumerate(line):
        while clock < phase + (k + 1) * half:
            lane.idle_cnt = 0
            lane._rx_line(level)
            clock += 1
    return receiver.bits


def test_a_setting_that_a_short_test_accepts():
    """LDIV 2.0 loses bits, as the proof says, and 2.996 does not."""
    rng = random.Random(1)
    bits = [1, 0] * 32 + [rng.getrandbits(1) for _ in range(12_000)]
    def good(ldiv):
        return received(ldiv, 100, bits, rng.random())[-11_900:-1] == bits[-11_900:-1]
    assert proof.prove(0, 100)[0] and all(good(proof.LDIV) for _ in range(4))
    assert not proof.prove(0, 100, 0x200)[0] and not all(good(0x200) for _ in range(4))
