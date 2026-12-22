"""Second reading of DSI (sealed list #31), written from the README, without
opening the programs or their first test.

Source: search extracts of the Wikipedia article on DSI (1200 baud Manchester,
one start bit, eight data bits, four stop bits) and the README's figures from
the DSI specification V2.0 (833 us +-10 %, 5 ms of settling time)."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng, ui

BIT = 2500 / 3
SCALE = 100
LINE = ui(0)


def halves(level):
    out = [1]
    for i in range(7, -1, -1):
        out += [level >> i & 1, 1 - (level >> i & 1)]
    return out + [0] * 4


async def gear(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(LINE, 0)
    await b.load(0, 'dsi/dsi_gear.cham', BIT / 16, ins=[LINE], in_right=False)
    await b.start(0)
    await b.wait(6000)
    return b


async def send(b, line, times=(1.0,), rest=5000):
    for i, v in enumerate(line):
        b.drive(LINE, v)
        await b.wait(BIT * times[i % len(times)])
    b.drive(LINE, 0)
    await b.wait(rest)


@cocotb.test()
async def cross_gear_uneven_bits(dut):
    """Bits that are 10 % short and 10 % long in turn, and at random, with
    the shortest rest of 5 ms between frames."""
    b, r = await gear(dut), rng('dsi1')
    levels = [0x00, 0xFF, 0x55, 0xAA] + [r.randrange(256) for _ in range(4)]
    got = cocotb.start_soon(b.get(0, len(levels), 1e6))
    for n, level in enumerate(levels):
        times = [(0.9, 1.1), (1.1, 0.9)][n % 2] if n < 4 else \
            [r.uniform(0.9, 1.1) for _ in range(21)]
        await send(b, halves(level), times)
    assert await got == levels, [hex(w) for w in got.result()]


@cocotb.test()
async def cross_gear_broken_frames(dut):
    """A frame that stops after n line bits, with the line low, then a good
    frame after 5 ms of rest. Then a line stuck high for 30 ms and a good
    frame. A broken frame may give 0x100 but never a level."""
    b, r = await gear(dut), rng('dsi2')
    seen = []

    async def collect():
        while True:
            seen.extend(await b.get(0, 1, 1e9))
    cocotb.start_soon(collect())
    for n in (1, 2, 5, 8, 14, 16):
        level = r.randrange(256)
        seen.clear()
        await send(b, halves(0xA6)[:n])
        await send(b, halves(level))
        assert seen[-1:] == [level] and all(w == 0x100 for w in seen[:-1]), (n, seen, level)
    seen.clear()
    b.drive(LINE, 1)
    await b.wait(30_000)
    await send(b, [])
    await send(b, halves(0x3C))
    assert seen[-1:] == [0x3C] and all(w == 0x100 for w in seen[:-1]), seen


@cocotb.test()
async def cross_controller_to_gear(dut):
    """The controller feeds the gear: queued levels, the rest between frames,
    and one more after a pause of the host."""
    b, r = Bench(dut, await reset(dut), scale=SCALE), rng('dsi3')
    pad = bidir(0)
    await b.load(0, 'dsi/dsi_controller.cham', BIT / 8, outs=[pad], out_right=False,
                 pull_bits=8)
    await b.load(1, 'dsi/dsi_gear.cham', BIT / 16, base=0x200, ins=[pad], in_right=False)
    await b.start(1, 0)
    levels = [0xFF, 0x00] + [r.randrange(256) for _ in range(3)]
    got = cocotb.start_soon(b.get(1, len(levels), 1e6))
    await b.put(0, levels[:4])
    await b.wait(100_000)
    await b.put(0, levels[4:])
    assert await got == levels, [hex(w) for w in got.result()]
    # From each start: 17 line bits, then low for 4 stop bits and 5 ms.
    e = b.edges(pad)[1:]
    t = [x for x, lv in e if lv]
    starts = [t[0]]
    for x in t:
        if x - starts[-1] > 18 * BIT:
            starts.append(x)
    assert len(starts) == len(levels), len(starts)
    for x, y in zip(starts, starts[1:]):
        assert y - x >= 21 * BIT * 0.999 + 5000, y - x
