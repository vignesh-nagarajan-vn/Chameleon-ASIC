"""Closes two holes in the tests of programs/am230x, found by changing single
instructions (docs/mutation-firmware.md). m165: the pause before the start
pulse was twice as long and no test noticed. m169: a reading began although the
host had not taken the last one."""

import cocotb

from test import reset
from blind_bench import Bench, bidir

LINE = bidir(0)


@cocotb.test()
async def cross_am230x_host_pause(dut):
    """The pause is the word's bits 31:16 in units of 64 us, and the start
    pulse its bits 15:0 in us, for more than one length."""
    b = Bench(dut, await reset(dut), scale=7.5, od=[LINE])
    await b.load(0, 'am230x/am230x_host.cham', 1.0, outs=[LINE], ins=[LINE],
                 in_right=False, autopush=True, push_bits=32)
    await b.start(0)
    starts = []
    for pause, pulse in ((10, 1000), (74, 800), (138, 1800)):
        sent = b.us()
        await b.put(0, [pause << 16 | pulse])
        await b.until(LINE, 0, 20000)
        starts.append(b.us() - sent)
        fell = b.us()
        await b.until(LINE, 1, 20000)
        assert abs(b.us() - fell - pulse) < 5, (pulse, b.us() - fell)
        assert await b.get(0, 1) == [0xFFFFFFFF]          # no sensor answers
    dut._log.info('from the word to the start pulse, in us: %s', starts)
    # The same time for the host's own write is in each of them.
    for k in (1, 2):
        assert abs(starts[k] - starts[k - 1] - 64 * 64) < 0.05 * 64 * 64, starts


@cocotb.test()
async def cross_am230x_host_waits_for_the_host(dut):
    """With two words in the RX FIFO the next start pulse waits until the host
    has read one. A reading does not fit before that."""
    b = Bench(dut, await reset(dut), scale=7.5, od=[LINE])
    await b.load(0, 'am230x/am230x_host.cham', 1.0, outs=[LINE], ins=[LINE],
                 in_right=False, autopush=True, push_bits=32)
    await b.start(0)
    await b.put(0, [1 << 16 | 800] * 3)                    # no sensor: a word each
    while await b.rx_level(0) < 2:
        await b.wait(100)
    begin = b.us()
    await b.wait(2000)
    assert not [t for t, v in b.edges(LINE, begin)[1:] if not v], 'a start pulse'
    assert await b.get(0, 1) == [0xFFFFFFFF]
    assert await b.until(LINE, 0, 2000) is not None, 'no third reading'
