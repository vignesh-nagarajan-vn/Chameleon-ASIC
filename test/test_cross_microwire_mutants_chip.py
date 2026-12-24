"""Closes a hole in the tests of programs/microwire, found by changing single
instructions (docs/mutation-firmware.md, m050): the controller gave up a busy
device after one unit of the time limit and no test noticed."""

import cocotb

from test import reset
from blind_bench import Bench, CLOCK_PS, out, ui

TICK = 4 * CLOCK_PS / 1e6
SK, SI, CS, SO = out(0), out(1), out(2), ui(0)
UNIT = 1024 * TICK                        # 68 us, the README's unit of the limit


@cocotb.test()
async def cross_microwire_busy_for_some_units(dut):
    """The status check of a write: a device that is busy for 3 of 8 units is
    ready in the end, and one that stays busy is given up after the limit."""
    b = Bench(dut, await reset(dut))
    b.drive(SO, 1)
    await b.load(0, 'microwire/microwire_controller.cham', TICK, outs=[SK, SI, None, CS],
                 ins=[SO, SO, SO], out_right=False, in_right=False, out_base=1, in_base=2,
                 side_base=0)
    await b.start(0)
    for limit, busy, still in ((8, 3, 0), (3, None, 1)):
        header = 24 << 27 | limit << 16 | 1 << 7
        await b.put(0, [header, 0xA2D5E680])
        await b.until(CS, 1)
        await b.until(CS, 0)
        b.drive(SO, 0)
        await b.until(CS, 1)
        begin = b.us()
        if busy:
            await b.wait(busy * UNIT)
            assert b.pin(CS) == 1, 'given up while the device was busy'
            b.drive(SO, 1)
        await b.until(CS, 0, 20 * UNIT)
        held = (b.us() - begin) / UNIT
        word = (await b.get(0, 1))[0]
        assert word >> 2 & 1 == still, (limit, busy, word)
        assert busy or limit - 0.1 < held < limit + 1.2, held
        b.drive(SO, 1)
