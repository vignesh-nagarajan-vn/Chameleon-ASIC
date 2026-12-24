"""Finding CF-2: programs/dali takes some overlapping answers for a clean yes.

Two control gears that answer yes (0xFF) at the same query pull the bus low
one after the other. The controller's README says that such an answer gives
0x200, and that the receiver rejects a frame without a stop time. When the
second gear starts 1.1 to 1.6 Te after the first, its last low pulse breaks the
stop time of the first answer, and the program still gives 0xFF. It looks at
the line again only 1.6 Te after the last bit. A DALI search uses the
difference to notice two gears with the same random address.
test/judges/dali_python.py found it."""

import cocotb

import test  # noqa: F401  puts tools/ on the path
from blind_bench import rng
from test_cross_dali_chip import INVALID, TE, TX, bench, halves


async def answers(dut, offset):
    """The host word for two gears that answer 0xFF, `offset` Te apart."""
    b, p = await bench(dut, 0, 'dali_controller.cham')
    first, second = halves(0xFF, 8), halves(0xFF, 8)
    await b.put(0, [rng('overlap').randrange(1 << 16) << 16 | 0x8000])
    await b.until(TX, 0)
    await b.wait((34 + 9) * TE)
    start = b.us()
    for t in sorted([*range(19), *(offset + k for k in range(19))]):
        await b.wait(start + t * TE - b.us())
        a = first[int(t)] if t < 18 else 1
        c = 1 if t < offset or t > offset + 17.9 else second[int(t - offset + 1e-6)]
        p.set(a & c)
    word, = await b.get(0, 1)
    return word


@cocotb.test(expect_fail=True)
async def cross_dali_overlap_short(dut):
    """CF-2: 1.3 Te apart."""
    word = await answers(dut, 1.3)
    assert word == INVALID, hex(word)


@cocotb.test()
async def cross_dali_overlap(dut):
    """2.3 Te apart: the program notices."""
    word = await answers(dut, 2.3)
    assert word == INVALID, hex(word)
