"""Closes a hole in the tests of several programs, found by changing single
instructions (docs/mutation-firmware.md, m116 and m164): a program did not turn
on one of its pins and no test noticed, because the tests use pins that are
always outputs. Here every engine pin is on a pin that can be an input too."""

import os

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT
from chameleon import asm, host

# Program, and the engine pins that its README says it drives all the time.
DRIVES = [
    ('cjtag/cjtag_probe.cham', 0b0001),
    ('cjtag/cjtag_target.cham', 0b0111),
    ('dcf77/dcf77_source.cham', 0b0001),
    ('dmx512/dmx512_tx.cham', 0b0001),
    ('i2s/i2s_controller.cham', 0b0111),
    ('ir_nec/nec_tx.cham', 0b0001),
    ('ir_rc5/rc5_tx.cham', 0b0001),
    ('ir_rc6/ir_rc6_tx.cham', 0b0001),
    ('ir_sirc/ir_sirc_tx.cham', 0b0001),
    ('morse/morse_tx.cham', 0b0001),
    ('tlc5620/tlc5620_controller.cham', 0b1111),
    ('wiegand/wiegand_reader.cham', 0b0011),
]


@cocotb.test()
async def cross_pins_are_driven(dut):
    """Each program drives the pins of its README while it waits for the first
    host word."""
    wrong = []
    for path, mask in DRIVES:
        spi = await reset(dut)
        for k in range(4):
            src = host.src_engine(0, k)
            await spi.write(host.xbar_bidir_addr(k), [host.route(src, src)])
        assert int(dut.uio_oe.value) & 15 == 0, path
        prog = asm.assemble_file(os.path.join(ROOT, 'programs', path))[0]
        await spi.write(prog.base, prog.words)
        await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(prog.config(), 0x100))
        await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
        await ClockCycles(dut.clk, 400)
        driven = int(dut.uio_oe.value) & 15
        if driven & mask != mask:
            wrong.append((path, bin(driven)))
    assert not wrong, wrong
