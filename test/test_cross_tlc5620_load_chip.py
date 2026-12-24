"""CF-3: programs/tlc5620/tlc5620_dac.cham loses a whole frame when LDAC falls up
to 170 ns before the last CLK edge and LOAD follows 500 ns after CLK falls.

Found by `cross_tlc5620_dac_ldac_near_clk` with BLIND_SEED=103. The program
handles the fall of LDAC first and looks at LOAD again only about 1 us after CLK
fell. A LOAD pulse of 250 ns, the shortest of the data sheet, is over then. The
README says that LDAC may move at any time while CLK is low, also right before
CLK rises."""

import cocotb

from test import reset
from blind_bench import Bench, ui
from chameleon import host

CLK, DATA, LOAD, LDAC = (ui(k) for k in range(4))


async def frame(dut, before, pulse):
    """One frame of 11 bits at 1 MHz. LDAC falls `before` us ahead of the last
    rise of CLK, LOAD 0.5 us after its fall, for `pulse` us. Returns the
    words the host gets."""
    b = Bench(dut, await reset(dut))
    for pin, level in ((CLK, 0), (DATA, 0), (LOAD, 1), (LDAC, 1)):
        b.drive(pin, level)
    await b.spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(1): 4})[0]])
    await b.load(0, 'tlc5620/tlc5620_dac.cham', 0.0666667, ins=[CLK, DATA, LOAD, LDAC],
                 in_right=False, in_base=1)
    await b.start(0)
    await b.wait(2)
    for k in range(11):
        if k == 10:
            b.drive(LDAC, 0)
            await b.wait(before)
        b.drive(CLK, 1)
        b.drive(DATA, 0x2A5 >> 10 - k & 1)
        await b.wait(0.5)
        b.drive(CLK, 0)
        await b.wait(0.5)
    b.drive(LOAD, 0)
    await b.wait(pulse)
    b.drive(LOAD, 1)
    await b.wait(3)
    words = []
    while await b.rx_level(0):
        words += await b.get(0, 1)
    return words


def good(words):
    """The LDAC word, then the frame: marker, 11 bits, LDAC at 0."""
    return (len(words) == 2 and words[0] == 0xFFFFF2FB
            and words[1] >> 3 == 1 << 11 | 0x2A5 and not words[1] & 4)


@cocotb.test()
async def cross_tlc5620_load_after_ldac_works(dut):
    """The same frame with LDAC 300 ns before CLK, and with a longer LOAD."""
    for before, pulse in ((0.3, 0.25), (0.1, 0.7)):
        got = await frame(dut, before, pulse)
        assert good(got), (before, pulse, [hex(w) for w in got])


@cocotb.test(expect_fail=True)
async def cross_tlc5620_load_after_ldac(dut):
    """CF-3. Remove expect_fail when the program is fixed."""
    got = await frame(dut, 0.1, 0.25)
    assert good(got), [hex(w) for w in got]
