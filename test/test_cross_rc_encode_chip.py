"""Cross test of programs/rc_encode (sealed list #4), written without reading
the program or its first test.

Source: the PT2262 data sheet V4.0 (Princeton, 07.2011), opened, but this copy
has no waveform pages. The times come from search extracts of other copies: a
bit is 32 oscillator periods, the sync bit 4 bits long with a pulse of 1/8
bit, a code word 12 code bits and a sync bit, a code frame 4 code words. Short
and long pulse, 1/8 and 3/8 bit, are general knowledge."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

SHORT, SCALE = 350, 600
RX = ui(0)
F, ZERO, ONE = 0b10, 0b00, 0b11


def word(code):
    return sum(v << 2 * k for k, v in enumerate(code))


def pulses(w):
    """25 pairs (high, low) in short pulses, the sync bit last."""
    return [(3, 1) if w >> k & 1 else (1, 3) for k in range(24)] + [(1, 31)]


def codes(name):
    r = rng(name)
    return [word([r.choice((F, ZERO, ONE)) for _ in range(12)]), 0xFFFFFF, 0]


@cocotb.test()
async def cross_rc_encode_tx(dut):
    """Three words queued: each a frame of four code words, no gap between
    them, the sync bit whole before the next word, the line low at the end."""
    b, sent = Bench(dut, await reset(dut), scale=SCALE), codes('cross rc tx')
    await b.load(0, 'rc_encode/rc_encode_tx.cham', SHORT, outs=[out(0)])
    await b.start(0)
    await b.put(0, sent)
    await b.wait(12 * 128 * SHORT + 40 * SHORT)
    while b.us() - b.edges(out(0))[-1][0] < 60 * SHORT:
        await b.wait(20 * SHORT)
    got = b.pulses(out(0))
    got = [us / SHORT for _, us in (got[1:] if got[0][0] == 0 else got)] + [31]
    want = [n for w in sent for _ in range(4) for pair in pulses(w) for n in pair]
    assert len(got) == len(want), (len(got), len(want))
    for k, (g, n) in enumerate(zip(got, want)):
        assert abs(g - n) < .15 or k % 50 == 49 and g > n, (k, g, n)
    assert b.pin(out(0)) == 0


async def receiver(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 0)
    await b.load(0, 'rc_encode/rc_encode_rx.cham', SHORT / 8, ins=[RX])
    await b.start(0)
    await b.wait(60 * SHORT)
    return b


async def play(b, seq, unit=SHORT):
    for high, low in seq:
        b.drive(RX, 1)
        await b.wait(high * unit)
        b.drive(RX, 0)
        await b.wait(low * unit)


async def collect(b, task):
    got = []
    while not task.done() or await b.rx_level(0):
        got += await b.get(0, await b.rx_level(0))
    return got


@cocotb.test()
async def cross_rc_encode_rx_frames(dut):
    """Frames of four from three encoders, 10 % slow, 10 % fast and exact, one
    behind the other."""
    b, sent = await receiver(dut), codes('cross rc rx')

    async def send():
        for w, speed in zip(sent, (1.1, .9, 1)):
            await play(b, pulses(w) * 4, SHORT * speed)
        await b.wait(20 * SHORT)
    got = await collect(b, cocotb.start_soon(send()))
    assert got == [w for w in sent for _ in range(4)], [hex(w) for w in got]


@cocotb.test()
async def cross_rc_encode_rx_noise(dut):
    """Noise before a frame, a code word cut in the middle, and one with a
    pulse too many. The whole words after them are read, nothing else is."""
    b, r, w = await receiver(dut), rng('cross rc noise'), codes('cross rc noise')[0]

    async def send():
        for bad in ([(r.uniform(.1, 5), r.uniform(.1, 5)) for _ in range(40)],
                    pulses(w)[:11], [(1, 3)] + pulses(w)):
            await play(b, bad)
            await b.wait(31 * SHORT)
            await play(b, pulses(w) * 2)
            await b.wait(31 * SHORT)
    got = await collect(b, cocotb.start_soon(send()))
    assert got == [w] * 6, [hex(v) for v in got]
