"""Closes a hole in the tests of programs/spi_target, found by changing single
instructions (docs/mutation-firmware.md, m327): the target let go of MISO for
some ticks after each byte and no test noticed, because the tests read MISO only
at the clock edges."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, ui

SCK, MOSI, CS, MISO = ui(0), ui(1), ui(2), bidir(0)
HALF = 64 / 60                       # us


@cocotb.test()
async def cross_spi_target_holds_miso(dut):
    """MISO is driven from the start of a selection to its end, also between
    the bytes, and is free before and after it."""
    b = Bench(dut, await reset(dut))
    b.drive(SCK, 0)
    b.drive(MOSI, 0)
    b.drive(CS, 1)
    await b.load(0, 'spi_target/spi_target.cham', 4 / 60, outs=[None, None, MISO],
                 ins=[SCK, MOSI, SCK, CS], out_right=False, in_right=False, out_base=2,
                 in_base=1, pull_bits=8, autopush=True, push_bits=8)
    await b.start(0)
    await b.wait(5)
    driven = []

    async def watch():
        while True:
            driven.append(int(dut.uio_oe.value) & 1)
            await b.wait(1 / 60)

    assert not int(dut.uio_oe.value) & 1
    b.drive(CS, 0)
    await b.wait(80 / 60)
    task = cocotb.start_soon(watch())
    for value in (0xA5, 0x3C, 0xFF):
        for k in range(7, -1, -1):
            b.drive(MOSI, value >> k & 1)
            await b.wait(HALF)
            b.drive(SCK, 1)
            await b.wait(HALF)
            b.drive(SCK, 0)
        assert await b.get(0, 1) == [value]
    await b.wait(HALF)
    task.cancel()
    b.drive(CS, 1)
    await b.wait(1)
    assert not int(dut.uio_oe.value) & 1
    assert len(driven) > 1000 and all(driven), 'MISO free for %d clocks' % driven.count(0)
