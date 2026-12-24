"""Closes a hole in the tests of programs/i2s, found by changing single
instructions (docs/mutation-firmware.md, m084): the first sample of the right
word took two input pins and no test noticed, because the other pin was 0."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

BITS = 16
SCK = 1.5                         # us


@cocotb.test()
async def cross_i2s_controller_input_beside(dut):
    """Received words are right aligned with zeros above them, also when the
    input pin beside the data line is 1. Together they are the bits that were
    on the line."""
    r = rng('i2s beside')
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 0)
    b.drive(ui(1), 1)
    await b.load(0, 'i2s/i2s_controller.cham', SCK / 4, outs=[out(0), out(1), out(2)],
                 ins=[ui(0), ui(1), ui(1), ui(1)], out_right=False, in_right=False, out_base=2)
    bits = [r.randrange(2) for _ in range(9 * BITS)]

    async def data():
        for bit in bits:
            b.drive(ui(0), bit)
            await b.until(0, 1)
            await b.until(0, 0)

    await b.start(0)
    task = cocotb.start_soon(data())
    await b.put(0, [BITS - 3, 0, 0])
    got = await b.get(0, 6)
    task.cancel()
    assert all(w < 1 << BITS for w in got), [hex(w) for w in got]
    text = ''.join('%d' % v for v in bits)
    assert ''.join('{:0{}b}'.format(w, BITS) for w in got) in text, [hex(w) for w in got]
