"""The learner (docs/learning) without the chip: its arithmetic, whole protocols of a
development key, and what it must not do."""
import random

import pytest

from chameleon.learn import GaveUp, checks, learner, traffic
from chameleon.protogen import draw, wire

KEY = 'dev-learn-1'


def heard(n, key=KEY):
    s = draw.draw(key, n)[0]
    frames, edges = traffic.traffic(s, '%s/%d' % (key, n))
    return s, frames, traffic.recorded(edges)


def exam(s, frames, mine, seed):
    """(speaks, listens): None each, or what is wrong. Without the chip."""
    chips = [wire.send(s, *f) for f in frames]
    said = [traffic.judge_said(s, wire.send(mine, *m), frames)
            for m in traffic.news(mine, chips, random.Random(seed))]
    new, flips, _ = traffic.fresh(s, seed)
    chips = [wire.send(s, *f, flips.get(n)) for n, f in enumerate(new)]
    return next((w for w in said if w), None), traffic.judge_heard(
        [traffic.reading(s, c) for c in chips], [traffic.reading(mine, c) for c in chips])


# One of each line code, with a CRC, a sum, an XOR, whitening, stuffing and parity among them
@pytest.mark.parametrize('n', range(1, 41))
def test_learns(n):
    s, frames, takes = heard(n)
    if s['code']['bits'] > 2:
        pytest.skip('a book of 8 or 16 words')
    assert exam(s, frames, learner.learn(takes), n) == (None, None)


def test_a_crc_from_differences():
    r = random.Random(1)
    field = dict(bits=16, poly=0x1021, init=0x1D0F, xorout=0x55AA)
    words = [format(r.getrandbits(40), '040b') for _ in range(12)]
    words = [int(w, 2) << 16 | wire.crc(field, w) for w in words]
    assert checks.crc_polys([words[0] ^ w for w in words[1:]], None, 'msb', 0)[0] == 0x11021
    words[5] ^= 1
    assert not checks.crc_polys([words[0] ^ w for w in words[1:]], None, 'msb', 0)


def test_a_whitener_from_its_output():
    r = random.Random(2)
    for _ in range(200):
        w = r.randint(5, 16)
        lfsr = dict(width=w, poly=r.randrange(1 << w) | 1, seed=r.randint(1, (1 << w) - 1))
        assert wire.white(checks.whitener(wire.white(lfsr, 40)), 200) == wire.white(lfsr, 200)
    assert checks.whitener(format(r.getrandbits(80), '080b')) is None


def test_noise_is_no_protocol():
    r = random.Random(3)
    takes = []
    for n in range(12):
        t, stamps = 0, []
        for _ in range(2 * r.randint(40, 60)):
            t += r.randint(100, 900)
            stamps.append(t)
        takes.append((-50000, 0, stamps, False))
    with pytest.raises(GaveUp):
        learner.learn(takes)


def test_the_exam_can_say_no():
    s, frames, takes = heard(1)
    good = learner.learn(takes)
    other, _, _ = heard(2)
    assert exam(s, frames, good, 1) == (None, None)
    chips = wire.send(s, *frames[0])
    assert traffic.judge_said(s, chips, frames) == 'the payload is not new'
    assert traffic.judge_said(other, chips, []) == 'the inventor refuses a frame'
    assert traffic.judge_heard([1, None], [1, 2]) and traffic.judge_heard([1, 2], [3, 3])
    assert traffic.judge_heard([1, 1, 2, None], [5, 5, 6, None]) is None
