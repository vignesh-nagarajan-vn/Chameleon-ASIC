"""Closes a hole in the tests of programs/rc_encode, found by changing single
instructions (docs/mutation-firmware.md, a007): the receiver took a word that had
no gap before it and no test noticed."""

import cocotb

from test import reset
from blind_bench import Bench, ui

SHORT, SCALE = 350, 600
RX = ui(0)
WORD = 0xAC2E8B


@cocotb.test()
async def cross_rc_encode_word_needs_a_gap(dut):
    """25 pulses of something else right before a whole word: the word does
    not count. The next one, after its gap, does."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 0)
    await b.load(0, 'rc_encode/rc_encode_rx.cham', SHORT / 8, ins=[RX])
    await b.start(0)
    await b.wait(60 * SHORT)

    async def play(seq):
        for high, low in seq:
            b.drive(RX, 1)
            await b.wait(high * SHORT)
            b.drive(RX, 0)
            await b.wait(low * SHORT)

    word = [(3, 1) if WORD >> k & 1 else (1, 3) for k in range(24)] + [(1, 31)]
    for before in range(24, 28):
        await play([(1, 3)] * before + word)
        assert await b.rx_level(0) == 0, before
    await play(word)
    assert await b.get(0, 1) == [WORD]
