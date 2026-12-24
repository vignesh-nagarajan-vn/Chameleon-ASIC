"""Closes two holes in the tests of programs/dcf77, found by changing single
instructions (docs/mutation-firmware.md). m184: the count field of a minute
with too few pulses was 1 and no test noticed. The README says that it is 0."""

import cocotb

from test import reset
from blind_bench import Bench, out, ui

SCALE = 60000
SECOND = 1e6


@cocotb.test()
async def cross_dcf77_wrong_count(dut):
    """Minutes of 1, 10 and 33 pulses, and a line that stays high."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(ui(0), 0)
    await b.load(2, 'dcf77/dcf77_receiver.cham', 4000, ins=[ui(0)])
    await b.start(2)
    await b.wait(2 * SECOND)
    for pulses in (1, 10, 33):
        for k in range(pulses):
            b.drive(ui(0), 1)
            await b.wait(0.2 * SECOND if k % 3 else 0.1 * SECOND)
            b.drive(ui(0), 0)
            await b.wait((0.8 if k % 3 else 0.9) * SECOND)
        await b.wait(SECOND)
        first, _ = await b.get(2, 2)
        assert first >> 27 == 0, (pulses, first >> 27)
    b.drive(ui(0), 1)
    await b.wait(3 * SECOND)
    first, _ = await b.get(2, 2)
    assert first >> 27 == 0, ('stuck', first >> 27)


@cocotb.test()
async def cross_dcf77_pulse_lengths(dut):
    """m188: the pulse of a 0 was 104 ms long, inside the 5 ms the first test
    allows. The program can be exact: 100 and 200 ms, 1 s apart."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'dcf77/dcf77_source.cham', 4000, outs=[out(0)], out_right=True,
                 autopull=True, pull_bits=32, side_base=0)
    await b.start(0)
    await b.put(0, [0b0110100 << 1, 0])
    await b.wait(8.5 * SECOND)
    edges = b.edges(out(0))
    rises = [t for t, v in edges if v][:8]
    widths = [round((next(u for u, v in edges if u > t and not v) - t) / 1000) for t in rises]
    assert widths[:7] == [200 if 0b0110100 >> k & 1 else 100 for k in range(7)], widths
    assert all(abs(y - x - SECOND) < 1000 for x, y in zip(rises, rises[1:])), rises
