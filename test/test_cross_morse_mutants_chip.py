"""Closes two holes in the tests of programs/morse, found by changing single
instructions (docs/mutation-firmware.md). m031: the transmitter did not turn its
pin on and no test noticed, because they use a pin that is always an output."""

import cocotb

from test import reset
from blind_bench import Bench, bidir

UNIT = 60000
SCALE = 15000


@cocotb.test()
async def cross_morse_drives_a_shared_pin(dut):
    """On a pin that can be an input too, the key is driven low before the
    first character and stays driven during an E (one unit)."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    assert not int(dut.uio_oe.value) & 1
    await b.load(0, 'morse/morse_tx.cham', UNIT / 24, outs=[bidir(0)], out_right=True)
    await b.start(0)
    await b.wait(UNIT)
    assert int(dut.uio_oe.value) & 1 and not int(dut.uio_out.value) & 1
    await b.put(0, [ord('e')])
    await b.until(bidir(0), 1, 10 * UNIT)
    begin = b.us()
    assert int(dut.uio_oe.value) & 1
    await b.until(bidir(0), 0, 10 * UNIT)
    assert abs((b.us() - begin) / UNIT - 1) < 0.05 and int(dut.uio_oe.value) & 1


@cocotb.test()
async def cross_morse_signal_code_spacing(dut):
    """m032: the space before a signal sent as a code (bit 15) was a tick, 1/24
    unit, too short. The README calls the lengths exact."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'morse/morse_tx.cham', UNIT / 24, outs=[bidir(0)], out_right=True)
    await b.start(0)
    await b.put(0, [ord('e'), 0x8002, ord('t'), 0x8003])        # E and T as codes
    await b.wait(18 * UNIT)
    got = [(lv, us / UNIT) for lv, us in b.pulses(bidir(0))]
    got = got[1:] if got[0][0] == 0 else got
    want = [(1, 1), (0, 3), (1, 1), (0, 3), (1, 3), (0, 3), (1, 3)]
    assert [lv for lv, _ in got[:7]] == [lv for lv, _ in want], got
    assert all(abs(w - n) < 0.02 for (_, w), (_, n) in zip(got, want)), got
