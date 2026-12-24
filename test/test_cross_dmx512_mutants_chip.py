"""Closes a hole in the tests of programs/dmx512, found by changing single
instructions (docs/mutation-firmware.md, m102): after a framing error a low of
less than 60 us counted as a break and no test noticed. ANSI E1.11 asks a
receiver for breaks of 88 us or more."""

import cocotb

from test import reset
from blind_bench import Bench, ui

RX = ui(0)


@cocotb.test()
async def cross_dmx512_rx_low_too_short(dut):
    """The last slot stays low for 75 us after its last 1, then come a mark
    and more bytes: a damaged slot, not a new packet. After a true break the
    receiver works again."""
    b = Bench(dut, await reset(dut))
    b.drive(RX, 1)
    await b.load(0, 'dmx512/dmx512_rx.cham', 1, ins=[RX])
    await b.start(0)
    await b.wait(20)

    async def slot(value, low=None):
        for k in range(9):
            b.drive(RX, 0 if k == 0 else value >> k - 1 & 1)
            await b.wait(4)
        if low:
            b.drive(RX, 0)
            await b.wait(low)
        b.drive(RX, 1)
        await b.wait(8 if low is None else 12)

    async def line():
        for last in (0x80, 0x40, 0xC1):
            b.drive(RX, 0)
            await b.wait(100)
            b.drive(RX, 1)
            await b.wait(12)
            await slot(0)
            await slot(last, 75 - (4 if last == 0x40 else 0))
            for value in (0x11, 0x22):
                await slot(value)
            await b.wait(100)

    task = cocotb.start_soon(line())
    got = await b.get(0, 6, timeout=5000)
    await task
    want = [0, 0x380, 0, 0x340, 0, 0x3C1]
    assert got == want, [hex(w) for w in got]
    assert await b.rx_level(0) == 0
