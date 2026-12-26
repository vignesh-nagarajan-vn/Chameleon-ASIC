"""Second test of programs/miller. The programs and their first test were not
opened, only the comment blocks at their top (docs/draw/second-tests.md).

Source: ECMA-340, 2nd edition, 9.2.1: 106 kbit/s, a bit is 128/fc, a pause is 2.0
to 3.0 us (table 2, t1). 11.2.1.5 and 9.2.1.1: a 1 has its pause in the middle of
the bit, a 0 has none after a 1 and one at the start else. A frame starts with a
pause at the start of a bit. It ends with a 0 and one bit without a pause."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

SCALE = 4
BIT = 128 / 13.56


def pauses(bits):
    """When each pause starts, in bits: the start, `bits`, and the end."""
    at, last = [0.0], 0
    for k, bit in enumerate(list(bits) + [0], 1):
        if bit:
            at.append(k + .5)
        elif not last:
            at.append(float(k))
        last = bit
    return at


def frame(data):
    """Bytes, lowest bit first, with odd parity after each."""
    return [b for x in data for b in [x >> k & 1 for k in range(8)] + [1 - bin(x).count('1') % 2]]


@cocotb.test()
async def cross_miller_send(dut):
    """Every pause at its place in frames of 1 to 72 bits, two frames queued
    together have an end between them."""
    b, r = Bench(dut, await reset(dut)), rng('send')       # not faster than life: a pause has 5 ticks
    await b.load(0, 'miller/miller_tx.cham', 1 / 1.695, outs=[out(0)], autopull=True)
    await b.start(0)
    await b.wait(40)
    sent = [[0, 1, 1, 0, 0, 1, 0], [1], [0], [1] * 32, [0] * 33, frame(r.randbytes(8))]
    words = []
    for bits in sent:
        words += [len(bits) - 1] + [sum(x << i for i, x in enumerate(bits[k:k + 32])) for k in range(0, len(bits), 32)]
    await b.put(0, words)
    await b.wait((len(sent[-1]) + 80) * BIT)
    edges = b.edges(out(0))
    falls = [(t, u - t) for (t, level), (u, _) in zip(edges[1:], edges[2:]) if not level]
    assert edges[1][1] == 0 and edges[-1][1] == 1, 'the carrier is on between frames'
    for n, bits in enumerate(sent):
        wanted = pauses(bits)
        mine, falls = falls[:len(wanted)], falls[len(wanted):]
        assert len(mine) == len(wanted), n
        for (t, width), at in zip(mine, wanted):
            # The document gives no tolerance. 7 kHz of 13.56 MHz is the width of the ISM band
            assert abs(t - mine[0][0] - at * BIT) < .1 + (t - mine[0][0]) * 7 / 13560, (n, at, (t - mine[0][0]) / BIT)
            assert 2.0 <= width <= 3.0, width
        if falls:       # the 0 and the idle bit at the end have to pass first
            gap = (falls[0][0] - mine[0][0]) / BIT - (len(bits) + 1)
            assert gap > 1.95, 'the next frame starts %.2f bits after the last bit' % gap
    assert not falls


@cocotb.test()
async def cross_miller_receive(dut):
    """A reader with pauses of 2.0 to 3.0 us, frames of 1 to 90 bits, 100 us apart,
    and frames that break off."""
    b, r = Bench(dut, await reset(dut), scale=SCALE), rng('receive')
    b.drive(ui(0), 1)
    await b.load(1, 'miller/miller_rx.cham', BIT / 32, base=0x100, ins=[ui(0)], in_right=False,
                 autopush=True, push_bits=16)
    await b.start(1)
    await b.wait(60)
    words = []

    async def host():
        while True:
            words.extend(await b.get(1, 1, 1e6))
    cocotb.start_soon(host())
    sent = [[0, 1, 1, 0, 0, 1, 0], [1, 0, 1, 0, 0, 1, 0], [1], [0], [1] * 15, [0] * 16, [1] * 16, [0, 1] * 8 + [1],
            frame(r.randbytes(10)), [r.randrange(2) for _ in range(31)], [r.randrange(2) for _ in range(32)]]
    for n, bits in enumerate(sent):
        width = [2.0, 3.0, 2.5][n % 3]
        start, clock = b.us(), BIT * [1, 1.005, .995][n % 3]
        for at in pauses(bits):
            await b.wait(max(0, start + at * clock - b.us()))
            b.drive(ui(0), 0)
            await b.wait(width if n % 2 else r.uniform(2.0, 3.0))
            b.drive(ui(0), 1)
        await b.wait(100)
        # The start and `bits`. After a last 0 there is one more 0, the end
        full = [0] + bits + ([] if bits[-1] else [0])
        while not words or words[-1] < 1 << 16:
            await b.wait(20)
            assert b.us() < start + 3000, [hex(w) for w in words]
        *data, count = words
        words.clear()
        count = ~count & 0xFFFFFFFF
        assert count == len(full), (n, count, len(full), [hex(w) for w in data])
        got = [w >> k & 1 for w in data[:count // 16] for k in range(15, -1, -1)]
        if count % 16:
            got += [data[-1] >> k & 1 for k in range(count % 16 - 1, -1, -1)]
        assert got == full, (n, got, full)
