"""Closes a hole in the tests of programs/dcf77, found by changing single
instructions (docs/mutation-firmware.md, m184): the count field of a minute
with too few pulses was 1 and no test noticed. The README says that it is 0."""

import cocotb

from test import reset
from blind_bench import Bench, ui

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
