"""Closes two holes in the tests of programs/avr_pdi, found by changing single
instructions (docs/mutation-firmware.md, m250 and m251): the target read DATA at
the falling edge of PDI_CLK, in a frame or while it waits for the link, and no
test noticed, because the test's programmer held each bit for a whole clock."""

import cocotb

from test import reset
from blind_bench import Bench, bidir

CLK, DATA = bidir(0), bidir(1)


@cocotb.test()
async def cross_pdi_target_reads_at_the_rise(dut):
    """DATA is right only from 0.3 periods before each rise of the clock to
    0.3 periods after it, and inverted for the rest of the period. Clocks with
    DATA low at the rise do not turn the link on."""
    b = Bench(dut, await reset(dut))
    b.drive(CLK, 1)
    b.drive(DATA, 1)
    await b.load(1, 'avr_pdi/pdi_target.cham', 4 / 60, outs=[None, DATA], ins=[CLK, DATA],
                 out_right=True, in_right=True, pull_bits=32, out_base=1, in_base=1)
    await b.start(1)

    async def bit(v, around):
        b.drive(CLK, 0)
        b.drive(DATA, around)
        await b.wait(0.2)
        b.drive(DATA, v)
        await b.wait(0.3)
        b.drive(CLK, 1)
        await b.wait(0.3)
        b.drive(DATA, around)
        await b.wait(0.2)

    async def line():
        for _ in range(20):
            await bit(0, 1)
        assert await b.rx_level(1) == 0, 'link on with DATA low at each rise'
        for _ in range(20):
            await bit(1, 1)
        for byte in values:
            d = [byte >> i & 1 for i in range(8)]
            for v in [0] + d + [sum(d) % 2, 1, 1]:
                await bit(v, 1 - v)
            for _ in range(8):
                await bit(1, 1)

    values = [0x5A, 0x01, 0x80, 0xFF]
    task = cocotb.start_soon(line())
    got = await b.get(1, 5, timeout=2000)
    await task
    assert got == [0x400] + [v | bin(v).count('1') % 2 << 8 | 0x200 for v in values], \
        [hex(w) for w in got]
