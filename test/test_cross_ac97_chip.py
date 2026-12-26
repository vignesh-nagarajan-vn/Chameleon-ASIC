"""Second test of programs/ac97. The programs and their first test were not opened,
only the README and the comment blocks at their top (docs/draw/second-tests.md).

Source: National LM4550 data sheet, AC Link serial interface: 256 bits a frame,
SYNC is high for 16 bits, the first bit of the tag comes with the clock after the
rise of SYNC, both sides change data with the rising edge of BIT_CLK and take it
with the falling edge. BIT_CLK has a duty cycle of 50 % with at most 20 % more or
less. A SYNC that rises within 255 clocks of the last one is ignored."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

BIT = 4 / 3


def split(frame):
    return [frame >> 240 - 16 * k & 0xFFFF for k in range(16)]


def bits(frame):
    return [frame >> 255 - k & 1 for k in range(256)]


def edges(b, clock, start):
    """The levels before each edge of the clock, and the edge: (time, up, value)."""
    rows = [(t / 1e6, v) for t, v in b.trace if t / 1e6 >= start]
    return [(t, y >> clock & 1, y) for (_, x), (t, y) in zip(rows, rows[1:]) if (x ^ y) >> clock & 1]


@cocotb.test()
async def cross_ac97_controller(dut):
    """The chip is the controller of a codec whose clock has duty cycles of 30 to
    70 %. The reply is the same in all frames, because the host reads it while the next
    one comes in."""
    b, r = Bench(dut, await reset(dut)), rng('controller')
    clock, back, sync, data = ui(0), ui(1), out(0), out(1)
    b.drive(clock, 0)
    b.drive(back, 0)
    prog = await b.load(0, 'ac97/ac97_controller.cham', 1 / 15, outs=[sync, data], ins=[clock, back],
                        in_right=False, in_base=1)
    sent = [r.getrandbits(256) | 1 << 255]
    # SYNC rises one bit before the tag and is high for 16 bits: pairs 255 and 0 to 14
    pairs = [int(k < 15 or k == 255) | v << 1 for k, v in enumerate(bits(sent[0]))]
    await b.spi.write(prog.labels['out'], [sum(p << 2 * i for i, p in enumerate(pairs[k:k + 16])) for k in range(0, 256, 16)])
    await b.spi.write(prog.labels['in'], [0] * 17)
    reply, start, count = r.getrandbits(256), b.us(), [0]

    async def codec():
        """It looks at SYNC with each rising edge and gives the first bit after the one
        that finds SYNC high, when the controller gives the first bit of the tag."""
        high, queue, was = .5, [], 0
        while True:
            level = b.pin(sync)
            b.drive(clock, 1)
            if not queue and level and not was:
                queue = bits(reply)
                count[0] += 1
                high = [.5, .3, .7][count[0] % 3]
            await b.wait(.015)
            b.drive(back, queue.pop(0) if queue else 0)
            was = level
            await b.wait(BIT * high)
            b.drive(clock, 0)
            await b.wait(BIT * (1 - high))
    await b.start(0)
    cocotb.start_soon(codec())
    got = []
    for _ in range(4):
        await b.get(0, 1, 900)
        got.append(sum(w << 240 - 16 * k for k, w in enumerate(await b.spi.read(prog.labels['in'], 16))))
    rows = edges(b, clock, start)
    falls = [(v >> sync & 1, v >> data & 1) for _, up, v in rows if not up]
    rises = [k for k in range(1, len(falls)) if falls[k][0] and not falls[k - 1][0]]
    assert len(rises) >= 2 and all(y - x == 256 for x, y in zip(rises, rises[1:])), rises
    for k in rises[:-1]:
        frame = falls[k:k + 257]
        assert [s for s, _ in frame] == [1] * 16 + [0] * 240 + [1], 'SYNC is not 16 bits long'
        assert [d for _, d in frame[1:]] == bits(sent[0]), 'SDATA_OUT'
    moves = [(t / 1e6, u, v) for (_, u), (t, v) in zip(b.trace, b.trace[1:])
             if t / 1e6 > start + 9 and (u ^ v) & (1 << sync | 1 << data)]
    for t, _, v in moves:                       # after the rise, and before the fall that takes it
        assert v >> clock & 1, 'a level moves while BIT_CLK is low, at %.2f us' % t
    # The first SYNC has no bit before the tag, so the codec is in step from the third frame on
    assert got[2:] == [reply] * 2, ([hex(g) for g in got], hex(reply))


@cocotb.test()
async def cross_ac97_codec(dut):
    """The chip is the codec. Two frames with a pause after them, so that the host
    can read, one with a second SYNC in the middle, which the data sheet says is
    ignored, and two back to back."""
    b, r = Bench(dut, await reset(dut)), rng('codec')
    clock, back, sync, data = out(0), out(1), ui(0), ui(1)
    b.drive(sync, 0)
    b.drive(data, 0)
    prog = await b.load(0, 'ac97/ac97_codec.cham', 1 / 15, outs=[clock, back], ins=[sync, data],
                        in_right=False, in_base=1, out_base=1)
    reply = r.getrandbits(256)
    await b.spi.write(prog.labels['out'], [sum(v << i for i, v in enumerate(bits(reply)[k:k + 16])) for k in range(0, 256, 16)])
    await b.spi.write(prog.labels['in'], [0] * 17)
    start, sent = b.us(), [r.getrandbits(256) for _ in range(5)]
    line = [(0, 0)] * 6
    for n, frame in enumerate(sent):
        if n in (1, 2, 3):
            line += [(0, 0)] * 180
        line[-1] = 1, line[-1][1]
        line += [(int(k < 15), v) for k, v in enumerate(bits(frame))]
        if n == 2:                              # a false SYNC, 100 bits after the true one
            line[-156] = 1, line[-156][1]
    line += [(0, 0)] * 9

    async def controller():
        for s, d in line:
            await b.until(clock, 0)
            await b.until(clock, 1)
            await b.wait(.015)
            b.drive(sync, s)
            b.drive(data, d)
    cocotb.start_soon(controller())
    await b.start(0)
    got = []
    for n in range(4):
        await b.get(0, 1 if n < 3 else 2, 900)
        got.append(sum(w << 240 - 16 * k for k, w in enumerate(await b.spi.read(prog.labels['in'], 16))))
    assert got == sent[:3] + sent[4:], ([hex(g) for g in got], [hex(g) for g in sent])
    await b.wait(9 * BIT)
    rows = edges(b, clock, start)[2:]
    highs = [(u - t, t2 - t) for (t, up, _), (u, _, _), (t2, _, _) in zip(rows, rows[1:], rows[2:]) if up]
    wrong = [(h, p) for h, p in highs if not .3 <= h / p <= .7]
    assert not wrong, 'BIT_CLK is high for %.2f of %.2f us' % wrong[0]
    falls = [(v >> sync & 1, v >> back & 1) for _, up, v in rows if not up]
    # The codec takes SYNC at the next rising edge and starts with the one after
    starts, k = [], 1
    while k < len(falls):
        if falls[k][0] and not falls[k - 1][0]:
            starts.append(k)
            k += 255
        k += 1
    assert len(starts) == 5
    for k in starts:
        found = [d for _, d in falls[k:k + 260]]
        at = [n for n in range(1, 4) if found[n:n + 256] == bits(reply)]
        assert at, 'SDATA_IN'
        assert at[0] == 1, 'the first bit comes %d clocks after SYNC' % at[0]
    for (_, x), (t, y) in zip(b.trace, b.trace[1:]):
        if t / 1e6 > start + 9 and (x ^ y) >> back & 1:
            assert y >> clock & 1, 'SDATA_IN moves while BIT_CLK is low, at %.2f us' % (t / 1e6)
