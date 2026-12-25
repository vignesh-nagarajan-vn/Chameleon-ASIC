"""Gray code through the chip pins (public draw #71): an encoder with 2 and 4
bits, and a reader with 8."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, out, rng, stack, named, refused

SIGROK_ID = 'graycode'
RATE = 15e6
TICK = 1 / 15
OVERHEAD = 20                           # ticks of a step besides the wait


def gray(n):
    return n ^ n >> 1


def check(samples, width, positions):
    """`positions` from the first one on. The last value is not shown."""
    ann = stack([(SIGROK_ID, {'avg_period': 0})], samples, RATE,
                {'d%d' % k: k for k in range(width)})
    got = [[t for _, t in named(SIGROK_ID, ann, name)] for name in ('phase', 'count')]
    size = 1 << width
    want = [[str(p % size) for p in positions[:-1]], [str(p) for p in positions[:-1]]]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_graycode_encoder_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('encoder')
    pins = tuple(out(k) for k in range(1, 5))
    prog = await b.load(2, 'graycode/gray_out.cham', TICK, outs=pins)
    for width in (2, 4):
        await b.spi.write(prog.labels['mask'], [(1 << width) - 1])
        await b.start(2)
        await b.wait(2)
        begin, positions, gaps = b.us(), [0], []
        for down, count in ((0, r.randrange(18, 30)), (1, r.randrange(20, 40)),
                            (0, r.randrange(3, 9))):
            ticks = r.randrange(20, 60)
            await b.put(2, [count - 1 | down << 8 | ticks << 16])
            for _ in range(count):
                positions.append(positions[-1] + (-1 if down else 1))
            gaps += [ticks] * (count - 1) + [None]
            await b.wait(count * (ticks + 25) * TICK)
        edges = sorted(t for p in pins for t, _ in b.edges(p, begin)[1:])
        assert len(edges) == len(positions) - 1, 'one line changes at a time'
        steps = [round((n - e) / TICK) for e, n in zip(edges, edges[1:])]
        extra = {s - g for s, g in zip(steps, gaps) if g is not None}
        assert extra == {OVERHEAD}, extra
        samples = b.samples(pins, RATE, start=begin)
        check(samples, width, positions)
    dut._log.info(refused(check, samples, width, positions[:-3] + [0, 1, 2]))
    at = edges[10] + 0.3
    dut._log.info(refused(check, b.samples(pins, RATE, start=begin,
                                           flip=[(pins[0], at, at + 0.3)]), width, positions))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_graycode_reader(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('reader')
    pins = tuple(bidir(k) for k in range(8))
    for p in pins:
        b.drive(p, 0)
    await b.load(2, 'graycode/gray_in.cham', TICK, ins=pins)
    await b.start(2)
    await b.wait(2)
    position, seen = 0, []
    for _ in range(40):
        position = position + r.choice((1, 1, 1, -1)) & 255
        for k, p in enumerate(pins):
            b.drive(p, gray(position) >> k & 1)
        assert await b.get(2, 1) == [position]
        seen.append(position)
    # Many steps faster than the host reads: the last position is right.
    for _ in range(30):
        position = position + 1 & 255
        for k, p in enumerate(pins):
            b.drive(p, gray(position) >> k & 1)
        await b.wait(0.4)
    got = []
    while not got or got[-1] != position:
        got += await b.get(2, 1)
        assert len(got) <= 4, got
