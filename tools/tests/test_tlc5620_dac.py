"""The DAC side of programs/tlc5620 on the golden model: LDAC moves at every
clock around the last CLK edge of a frame and around LOAD, on every phase of the
engine's slot, at the shortest times of the data sheet. This is FV-54
(docs/firmware-verification.md). test/test_cross_tlc5620_load_chip.py does the
same on the RTL in coarser steps."""

import os

import pytest

from chameleon import asm, model

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
(PROGRAM,) = asm.assemble_file(os.path.join(ROOT, 'programs', 'tlc5620', 'tlc5620_dac.cham'))
UPDATE = 0xFFFFF2FB
CLK, DATA, LOAD, LDAC = 1, 2, 4, 8
HALF, PULSE, GAP = 30, 15, 3        # clocks of 60 MHz: 500, 250 and 50 ns
SURE = 16                           # the README: 270 ns after LOAD fell
FILTER = 4                          # clocks, on DATA


def run(load, moves, phase, wide=PULSE, gap=GAP, first=0b101, second=0b011):
    """Two frames of 3 bits. Times count from the last fall of CLK in the first
    one. There LOAD falls at `load` for `wide` clocks, and CLK rises no sooner than
    `gap` clocks after it. `moves` are the (time, level) of LDAC, and
    it starts at the other level. Returns [(time, word)]."""
    m = model.Model()
    m.load_program(0, PROGRAM, start=True, div=0x100, in_right=0, in_base=1)
    follow = max(load + wide + gap, HALF)           # the next rise of CLK
    events = [(t, LDAC, v) for t, v in moves]
    for begin, value in ((-5 * HALF, first), (follow, second)):
        for k in range(3):
            t = begin + 2 * HALF * k
            events += [(t, CLK, 1), (t + HALF, CLK, 0)]
            # Right only from 50 ns before the fall of CLK to 67 ns after it.
            bit = value >> 2 - k & 1
            events += [(t + FILTER, DATA, 1 - bit), (t + HALF - GAP + FILTER, DATA, bit),
                       (t + HALF + 4 + FILTER, DATA, 1 - bit)]
    last = follow + 5 * HALF + HALF
    events += [(load, LOAD, 0), (load + wide, LOAD, 1), (last, LOAD, 0), (last + PULSE, LOAD, 1)]
    at = {}
    for t, pin, v in events:
        at.setdefault(t, []).append((pin, v))
    pads, words = LOAD | (0 if moves[0][1] else LDAC), []
    for t in range(-5 * HALF - 80 - phase, last + 80):
        for pin, v in at.get(t, ()):
            pads = pads | pin if v else pads & ~pin
        m.pad_in[0] = pads
        value = m.host_pop(0)
        if value is not None:
            words.append((t, value))
        m.step()
    assert m.engines[0].status == model.RUNNING
    return words


def problem(load, moves, phase, wide=PULSE, gap=GAP):
    """What is wrong with the words, or None."""
    words = [w for _, w in run(load, moves, phase, wide, gap)]
    if not moves[0][1]:
        falls = 1
    else:                           # it starts low, which is an update too
        if words[:1] != [UPDATE]:
            return 'no update at the start', words
        words, falls = words[1:], 0
    if words.count(UPDATE) != falls or len(words) != 2 + falls:
        return 'count', words
    frames = [w for w in words if w != UPDATE]
    if [w >> 3 for w in frames] != [0b1101, 0b1011] or any(w & 3 for w in frames):
        return 'bits', words
    if falls and moves[0][0] < load and words[0] != UPDATE:
        return 'order', words
    level = 1 - moves[0][1]
    for t, v in moves:
        level = v if t < load else level
    if not any(load <= t < load + SURE for t, _ in moves) and frames[0] >> 2 & 1 != level:
        return 'level', words
    if frames[1] >> 2 & 1 != moves[-1][1]:
        return 'second level', words
    return None


def spots(kind, load, wide, gap):
    """The clocks from the fall of CLK before the last one to the second rise in
    the next frame. A pulse that begins while CLK is high, or in the clock in which
    it falls, can be missed, says the README."""
    follow = max(load + wide + gap, HALF)
    if kind == 'pulse':
        return [*range(-2 * HALF + 1, -HALF), *range(1, follow),
                *range(follow + HALF + 1, follow + 2 * HALF)]
    return range(-2 * HALF + 1, follow + 2 * HALF)


KINDS = {'falls': lambda t: [(t, 0)], 'rises': lambda t: [(t, 1)],
         'pulse': lambda t: [(t, 0), (t + PULSE, 1)]}


@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('load, wide, gap', [
    (3, PULSE, GAP), (6, PULSE, GAP), (11, PULSE, GAP), (15, PULSE, GAP), (26, PULSE, GAP),
    (48, PULSE, GAP), (6, 20, 7), (6, 20, 10), (6, 35, GAP), (6, 35, 12)])
def test_ldac_near_load(kind, load, wide, gap):
    wrong = [(t, phase, *bad) for t in spots(kind, load, wide, gap) for phase in range(4)
             if (bad := problem(load, KINDS[kind](t), phase, wide, gap))]
    assert not wrong, (len(wrong), wrong[:5])


@pytest.mark.parametrize('phase', range(4))
def test_a_lost_edge_is_seen(phase):
    """The check itself: LOAD low for 50 ns only is too short for the program."""
    global PULSE
    keep, PULSE = PULSE, 3
    try:
        assert any(problem(load, [(-40, 0)], phase, PULSE) for load in range(3, 12))
    finally:
        PULSE = keep
