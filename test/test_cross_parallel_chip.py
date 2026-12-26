"""Second test of programs/parallel. The programs and their first test were not
opened, only the comment blocks at their top (docs/draw/second-tests.md).

There is no standard. The rules are those of any synchronous bus: one rising edge
for each item, also for two equal ones, no edge without an item, and data that is
stable around it."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui

DATA, CLK = [bidir(k) for k in range(8)], out(0)


@cocotb.test()
async def cross_parallel_send(dut):
    """Words with pauses and without, equal bytes in a row, both clock edges."""
    b, r = Bench(dut, await reset(dut)), rng('send')
    tick = 2 / 15
    await b.load(0, 'parallel/parallel_tx.cham', tick, outs=DATA, autopull=True)
    await b.load(1, 'parallel/parallel_clock.cham', tick, base=0x100, outs=[CLK])
    await b.start(1, 0)
    await b.wait(5)
    items = bytes(4) + b'\xff\xff\x00\x00' + bytes([7, 7, 7, 7]) + r.randbytes(48)
    start = b.us()
    for k in range(0, len(items), 4):
        await b.put(0, [int.from_bytes(items[k:k + 4], 'little')])
        if r.random() < .4:
            await b.wait(r.uniform(0, 12))
    await b.wait(30)
    rows = [(t / 1e6, v & 1, v >> 8 & 0xFF) for t, v in b.trace if t / 1e6 >= start]
    moves = [t for (_, _, x), (t, _, y) in zip(rows, rows[1:]) if x != y]
    seen = []
    for (_, was, _), (t, clock, data) in zip(rows, rows[1:]):
        if was != clock and clock:
            seen.append(data)
            near = [m - t for m in moves if -2.5 * tick < m - t < 2.5 * tick]
            assert not near, 'data moves %.2f us from the rising edge' % near[0]
        elif was != clock:                  # an inverted route takes the falling edge
            assert not [m for m in moves if abs(m - t) < 1.5 * tick], 'data moves at the falling edge'
    assert bytes(seen) == items, (len(seen), bytes(seen).hex())
    assert not rows[-1][1]


@cocotb.test()
async def cross_parallel_receive(dut):
    """Bursts of 8 and 16 items at 1.9 million a second, with 160 ns of hold and
    then the opposite levels, any duty cycle, pauses of any length."""
    b, r = Bench(dut, await reset(dut)), rng('receive')
    clock = ui(4)
    for pin in DATA + [clock]:
        b.drive(pin, 0)
    for engine in 0, 1:
        await b.load(engine, 'parallel/parallel_rx.cham', 1 / 15, base=0x100 * engine,
                     ins=DATA[4 * engine:4 * engine + 4] + [clock], autopush=True)
    await b.start(0, 1)
    await b.wait(3)
    for burst in range(8):
        items = r.randbytes(8 * r.randrange(1, 3))
        if burst == 1:
            items = b'\x55' * 8
        for item in items:
            high = r.uniform(.17, .36)
            for k, pin in enumerate(DATA):
                b.drive(pin, item >> k & 1)
            await b.wait(.1)
            b.drive(clock, 1)
            await b.wait(.16)
            for k, pin in enumerate(DATA):  # no longer valid
                b.drive(pin, 1 - (item >> k & 1))
            await b.wait(high - .16)
            b.drive(clock, 0)
            await b.wait(.434 - high)
            if r.random() < .1:
                await b.wait(r.uniform(0, 5))
        n = len(items) // 8
        low, up = await b.get(0, n, 200), await b.get(1, n, 200)
        got = bytes((low[k // 8] >> 4 * (k % 8) & 15) | (up[k // 8] >> 4 * (k % 8) & 15) << 4 for k in range(8 * n))
        assert got == items, (burst, items.hex(), got.hex())
