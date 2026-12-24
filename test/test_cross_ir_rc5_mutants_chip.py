"""Closes a hole in the tests of programs/ir_rc5, found by changing single
instructions (docs/mutation-firmware.md, a058): after an error the lowest bit of
the host word was always 1 and no test noticed, because the line of a frame that
is cut off goes idle, which reads as a 1."""

import cocotb

from test import reset
from blind_bench import Bench, ui

HALF, SCALE = 889, 500
RX = ui(0)


@cocotb.test()
async def cross_ir_rc5_error_word(dut):
    """The signal stays at mark after 5 bits: bit 15, and the bits read so far
    with a 0 at the end. The next frame is good."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 1)
    await b.load(0, 'ir_rc5/rc5_rx.cham', HALF / 16, ins=[RX], in_right=False)
    await b.start(0)
    await b.wait(8 * HALF)

    async def play(bits):
        for v in bits:                          # 0 on the pin is a mark
            b.drive(RX, v)
            await b.wait(HALF)
            b.drive(RX, 1 - v)
            await b.wait(HALF)

    await play([1, 1, 0, 1, 0])
    b.drive(RX, 0)
    await b.wait(6 * HALF)
    b.drive(RX, 1)
    await b.wait(20 * HALF)
    got = await b.get(0, await b.rx_level(0))
    assert got and got[0] == 0x8000 | 0b110100, [hex(w) for w in got]
    word = 0b11010011010110
    await play([word >> k & 1 for k in range(13, -1, -1)])
    b.drive(RX, 1)
    await b.wait(20 * HALF)
    assert await b.get(0, 1) == [word]
