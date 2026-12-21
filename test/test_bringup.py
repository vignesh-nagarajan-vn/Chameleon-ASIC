"""Run the board checks with the demo board replaced by Tiny Tapeout pins."""
import sys

import cocotb
from cocotb.triggers import ClockCycles

from test import ROOT, asm, reset

sys.path.insert(0, ROOT)
from bringup.micropython.chameleon import Board, Chameleon, host
from bringup.selftest import selftest


class Pins:
    def __init__(self, dut, spi):
        self.dut = dut
        self.spi = spi
        self.xfer = spi.xfer

    async def inputs(self, value):
        self.spi.ui = 128 | value
        self.dut.ui_in.value = self.spi.ui
        await ClockCycles(self.dut.clk, 10)
        # The board releases UIO before each UI transition. Feed back driven pads.
        self.dut.uio_in.value = self.bidir()
        await ClockCycles(self.dut.clk, 10)

    def outputs(self):
        return int(self.dut.uo_out.value)

    async def drive(self, mask, value):
        assert not int(self.dut.uio_oe.value) & mask
        self.dut.uio_in.value = value & mask
        await ClockCycles(self.dut.clk, 10)

    def bidir(self):
        return int(self.dut.uio_out.value) & int(self.dut.uio_oe.value)


class FakeBoard:
    """Record rising edges and serve a fixed MISO reply to the SDK transport."""
    def __init__(self):
        self.uio_oe_pico = self
        self.ui_in = self
        self.uo_out = self
        self.sent = []
        self.reply = 0
        self.last = 128

    @property
    def value(self):
        return (self.reply >> (64 - len(self.sent)) & 1) << 7

    @value.setter
    def value(self, v):
        if v & 64 and not self.last & 64:
            assert v & 128 == 0 and self.last == v ^ 64
            self.sent.append(v >> 5 & 1)
        self.last = v


async def check_transport():
    tt = FakeBoard()
    bus = Board(tt, lambda _: None)
    chip = Chameleon(bus)
    for version in (1, 2):
        tt.reply = 0x43480000 + version
        tt.sent.clear()
        assert await chip.identify() == version
        assert tt.last == 128
        assert tt.sent == [b >> i & 1 for b in host.read_frame(0x1400, 1)
                           for i in reversed(range(8))]
    tt.reply = 0
    tt.sent.clear()
    try:
        await chip.identify()
    except ValueError:
        assert chip.version is None
    else:
        raise AssertionError("invalid ID accepted")


@cocotb.test()
async def chip_bringup(dut):
    await check_transport()
    for name, words in (("echo", selftest.ECHO), ("loop", selftest.LOOP)):
        assert asm.assemble_file(ROOT + "/bringup/selftest/" + name + ".cham")[0].words == words
    chip = Chameleon(Pins(dut, await reset(dut)))
    assert await selftest.run(chip)
