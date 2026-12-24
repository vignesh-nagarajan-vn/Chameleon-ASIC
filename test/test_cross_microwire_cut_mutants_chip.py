"""Closes a hole in the tests of programs/microwire, found by changing single
instructions (docs/mutation-firmware.md, a023): the EEPROM took a command to
lock its cells that was cut off before the last address bit, and no test
noticed. The tests cut off other commands."""

import cocotb

import test_cross_microwire_chip as mw


@cocotb.test()
async def cross_eeprom_lock_broken_off(dut):
    """EWEN, then EWDS without its last clock: the cells can still be written.
    After a whole EWDS they cannot."""
    e = await mw.Eeprom().start(dut, [0] * 64)
    await e.select(mw.EWEN, low=1)
    await e.select(mw.EWDS[:-1], low=1)
    await e.select(mw.cmd(mw.WRITE, 7, 0x1234))
    await e.ready()
    assert await e.read(7) == 0x1234
    await e.select(mw.EWDS, low=1)
    await e.select(mw.cmd(mw.WRITE, 7, 0x4321), low=1)
    await e.b.wait(5)
    assert await e.read(7) == 0x1234
