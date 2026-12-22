"""Cross test of programs/ir_nec by a session that did not write it and did
not open the program or its test (docs/prereg/cross-test-brief.md).

Source of the rules: SB-Projects, "NEC Protocol" (sbprojects.net), opened for
this test: leader 9 ms + 4.5 ms, bits 1.125 or 2.25 ms with a 560 us mark, LSB
first, command sent twice, repeat code 9 ms + 2.25 ms + 560 us every 110 ms."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

SCALE = 500
TICK = 562.5 / 16
RX = ui(0)
T = 560


async def start(dut, name, engine, **pins):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 1)
    await b.load(engine, 'ir_nec/%s.cham' % name, TICK, **pins)
    await b.start(engine)
    return b


def levels(code, bits=32):
    """(level, us) list of one frame from the source's description."""
    seq = [(0, 9000), (1, 4500)]
    for k in range(bits):
        seq += [(0, T), (1, 2250 - T if code >> k & 1 else 1125 - T)]
    return seq + [(0, T)]


REPEAT = [(0, 9000), (1, 2250), (0, T)]


def code(address, command):
    return address | command << 16 | (command ^ 0xFF) << 24


async def play(b, seq, idle, speed=1.0):
    for level, us in seq:
        b.drive(RX, level)
        await b.wait(us * speed)
    b.drive(RX, 1)
    await b.wait(idle)


@cocotb.test()
async def cross_nec_tx_queue(dut):
    """Frames with repeats queued together: every mark and space, and the time
    between starts, for the values with the fewest and the most ones."""
    b = await start(dut, 'nec_tx', 0, outs=[out(0)])
    r = rng('nec tx')
    words = [(0x0000, 0x00, 2), (0xFFFF, 0xFF, 0), (r.randrange(1 << 16), r.randrange(256), 1)]
    await b.put(0, [a | c << 16 | n << 24 for a, c, n in words])
    starts = sum(1 + n for _, _, n in words)
    await b.wait((starts - 0.2) * 110e3 - (b.us() - b.begin))
    seen = b.pulses(out(0))
    seen = seen[next(k for k, (lv, w) in enumerate(seen) if lv == 0):]
    want = []
    for a, c, n in words:
        want.append(levels(code(a, c)))
        want += [REPEAT] * n
    pos, at, begins = 0, 0, []
    for seq in want:
        begins.append(at)
        for level, us in seq:
            assert seen[pos][0] == level and abs(seen[pos][1] - us) < 0.03 * us + 20, \
                (pos, seen[pos], us)
            at += seen[pos][1]
            pos += 1
        if pos < len(seen):
            at += seen[pos][1]
            pos += 1
    assert pos >= len(seen)
    gaps = [y - x for x, y in zip(begins, begins[1:])]
    assert all(107e3 < g < 111e3 for g in gaps), gaps


@cocotb.test()
async def cross_nec_rx_after_errors(dut):
    """Every frame after a broken one arrives: a frame cut in a mark, one cut
    in a space, one with a missing last mark, and a new leader soon after."""
    b = await start(dut, 'nec_rx', 1, ins=[RX])
    r = rng('nec rx')
    await b.wait(5000)
    for cut in (1, 2, 3, 20, 35, 66):
        good = code(r.randrange(1 << 16), r.randrange(256))
        await play(b, levels(code(r.randrange(1 << 16), r.randrange(256)))[:cut], 20000)
        await play(b, levels(good), 12000)
        got = await b.get(1, 1)
        if await b.rx_level(1):
            got += await b.get(1, 1)
        assert got[-1] == good & 0xFFFFFF, (cut, [hex(w) for w in got])
        assert all(w == 0x40000000 for w in got[:-1]), (cut, [hex(w) for w in got])


@cocotb.test()
async def cross_nec_rx_repeats_and_noise(dut):
    """Repeat codes after a frame, short glitches between them, and marks that
    a receiver module makes longer or shorter."""
    b = await start(dut, 'nec_rx', 1, ins=[RX])
    r = rng('nec noise')
    await b.wait(5000)
    for stretch in (0, 100, -100):
        good = code(r.randrange(1 << 16), r.randrange(256))
        seq = [(lv, us + (stretch if lv == 0 else -stretch)) for lv, us in levels(good)]
        await play(b, seq, 10000)
        assert await b.get(1, 1) == [good & 0xFFFFFF]
        for _ in range(2):
            await play(b, [(0, 150), (1, 3000), (0, 300)], 6000)
            await play(b, REPEAT, 10000)
            assert await b.get(1, 1) == [0x01000000]
    bad = code(0x1234, 0x56) ^ 1 << 29
    await play(b, levels(bad), 10000)
    (word,) = await b.get(1, 1)
    assert word == 0x80561234, hex(word)
    assert await b.rx_level(1) == 0
