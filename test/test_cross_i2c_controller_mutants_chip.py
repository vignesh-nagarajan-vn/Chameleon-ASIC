"""Closes a hole in the tests of programs/i2c_controller, found by changing
single instructions (docs/mutation-firmware.md, m300): i2c_controller did not
wait for SCL to be high before a START and no test noticed."""

import cocotb

from test import reset
from blind_bench import Bench, bidir

SCL, SDA = bidir(0), bidir(1)


@cocotb.test()
async def cross_i2c_controller_waits_for_scl(dut):
    """Another device holds SCL low when the host word arrives. SDA must not
    fall before SCL is high: that would be no START condition."""
    b = Bench(dut, await reset(dut), od=[SCL, SDA])
    b.drive(SCL, 0)
    await b.load(0, 'i2c_controller/i2c_controller.cham', 1.0667, outs=[SCL, SDA],
                 ins=[SCL, SDA], od=[SCL, SDA])
    await b.start(0)
    await b.put(0, [~(0xA0 << 8 | 0x5A) & 0xFFFFFFFF])
    await b.wait(60)
    assert b.pin(SDA) == 1, 'SDA fell while SCL was held low'
    b.drive(SCL, None)
    assert await b.until(SDA, 0, 60) is not None, 'no START'
    assert b.pin(SCL) == 1, 'SDA fell while SCL was low'
