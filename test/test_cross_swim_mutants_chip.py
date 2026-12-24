"""Closes a hole in the tests of programs/swim, found by changing single
instructions (docs/mutation-firmware.md, a070): at low speed the debugger did not
notice that a target stopped before it sent the data of a read, and no test
noticed. The tests had a silent target only while the debugger sends."""

import cocotb

import test_cross_swim_chip as swim


class Quiet(swim.Target):
    """Takes the whole command of a read and then sends nothing."""

    async def byte_out(self, value):
        await self.b.wait(1e6)


@cocotb.test()
async def cross_swim_silent_before_data(dut):
    """Status 0x102 at both speeds, and no byte before it."""
    model = swim.Target
    swim.Target = Quiet
    try:
        for fast in (False, True):
            b, target = await swim.bench(dut, {}, fast)
            got = await swim.run(b, swim.read(0x1234, 1), 1, 3000)
            assert target.frames == 5, target.frames
            assert got == [swim.SILENT], (fast, [hex(w) for w in got])
    finally:
        swim.Target = model
