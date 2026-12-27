"""A frame of programs/ir_nec that is longer than 32 bits, written on 2026-12-27
from NEC's own data sheet of the uPD6121 and uPD6122 (U10114EJ6V0DS00).

Section 2, caution 2: a receiver has to check that all 32 bits are decoded and
that no signal follows as a 33rd bit. Other remotes send 42 or 48 bits after the
same leader. Section 1: the oscillator may be 400 to 500 kHz, and every time in
the sheet is for 455 kHz."""

import cocotb

from test import reset  # noqa: F401  puts the tools on the path
from blind_bench import rng
from test_cross_ir_nec_chip import REPEAT, RX, code, levels, play, start

TIMING_ERROR = 0x40000000


@cocotb.test()
async def cross_nec_rx_too_long(dut):
    """33, 42 and 48 bits after a leader: no frame, one timing error. The 32
    bits in front are a perfect frame. The next good frame arrives."""
    b = await start(dut, 'nec_rx', 1, ins=[RX])
    r = rng('nec length')
    await b.wait(5000)
    for bits in (33, 42, 48):
        for tail in (0, (1 << 16) - 1):         # the 33rd bit as 0 and as 1
            first = code(r.randrange(1 << 16), r.randrange(256))
            await play(b, levels(first | tail << 32, bits), 12000)
            got = await b.get(1, await b.rx_level(1))
            assert got == [TIMING_ERROR], (bits, tail, [hex(w) for w in got])
        good = code(r.randrange(1 << 16), r.randrange(256))
        await play(b, levels(good), 12000)
        assert await b.get(1, 1) == [good & 0xFFFFFF]


@cocotb.test()
async def cross_nec_rx_oscillator(dut):
    """A transmitter with a 400 kHz and with a 500 kHz resonator: a frame, then
    two repeat codes."""
    b = await start(dut, 'nec_rx', 1, ins=[RX])
    r = rng('nec oscillator')
    await b.wait(5000)
    for khz in (400, 455, 500):
        good = code(r.randrange(1 << 16), r.randrange(256))
        await play(b, levels(good), 12000, 455 / khz)
        assert await b.get(1, 1) == [good & 0xFFFFFF], khz
        for _ in range(2):
            await play(b, REPEAT, 12000, 455 / khz)
            assert await b.get(1, 1) == [0x01000000], khz


@cocotb.test()
async def cross_nec_rx_short_marks(dut):
    """An infrared receiver module changes the length of every mark, and gives
    the difference to the space behind it. Marks of half and of one and a half
    times their length, in front of ones and of zeros, then a repeat code."""
    b = await start(dut, 'nec_rx', 1, ins=[RX])
    r = rng('nec marks')
    await b.wait(5000)
    for change in (-281, 281, -240):
        def module(pulses):
            return [(lv, us + (change if lv == 0 else -change)) for lv, us in pulses]
        for data in (0xFFFF, 0, r.randrange(1 << 16)):
            good = code(data, r.randrange(256))
            await play(b, module(levels(good)), 12000)
            assert await b.get(1, 1) == [good & 0xFFFFFF], (change, hex(good))
        await play(b, module(REPEAT), 12000)
        assert await b.get(1, 1) == [0x01000000], change
