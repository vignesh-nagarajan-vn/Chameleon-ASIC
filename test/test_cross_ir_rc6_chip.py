"""Cross test of programs/ir_rc6 (sealed list #35), written without its
.cham files or its chip test. Source: search extracts of the SB-Projects page
on RC-6 (t = 444 us, leader 6t and 2t, start bit 1, three mode bits, a
trailer bit of double width) and general knowledge (a 1 is mark then space,
6t free of signal after a frame)."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui


t = 16e6 / 36000
IR = out(0)


def levels(mode, toggle, data, bits):
    """The frame as (mark?, units), runs merged."""
    out_ = [(1, 6), (0, 2)]
    for v in [1] + [mode >> k & 1 for k in (2, 1, 0)]:
        out_ += [(v, 1), (1 - v, 1)]
    out_ += [(toggle, 2), (1 - toggle, 2)]
    for k in range(bits - 1, -1, -1):
        v = data >> k & 1
        out_ += [(v, 1), (1 - v, 1)]
    runs = []
    for v, n in out_:
        if runs and runs[-1][0] == v:
            runs[-1][1] += n
        else:
            runs.append([v, n])
    return runs if runs[-1][0] else runs[:-1]


@cocotb.test()
async def cross_rc6_tx_modes(dut):
    """Every bit pattern at its extremes: all zeros, all ones, one data bit,
    32 bits, every mode bit, both toggles. 6t of silence behind each."""
    r = rng('rc6 tx')
    b = Bench(dut, await reset(dut), scale=400)
    await b.load(0, 'ir_rc6/ir_rc6_tx.cham', t / 8, outs=[IR], out_right=False,
                 in_right=False)
    await b.start(0)
    frames = [(0, 0, 0, 16), (0, 1, 0xFFFF, 16), (5, 1, 1, 1), (2, 0, r.getrandbits(32), 32)]
    words = []
    for m, g, d, n in frames:
        words += [1 << 31 | m << 28 | g << 27 | n - 1 << 22, d << 32 - n]
    await b.put(0, words)
    await b.wait(240 * t * 2.6)
    e = b.edges(IR)
    e = e[1:] if e[0][1] == 1 else e[2:]
    starts = []
    for f in frames:
        starts.append(e[0][0])
        want = levels(*f)
        for k, (v, n) in enumerate(want):
            (a, level), (c, _) = e[0], e[1]
            assert level == 1 - v and abs(c - a - n * t) < 0.15 * t, (f, k, v, n, (c - a) / t)
            e = e[1:]
        if len(e) > 1:
            assert e[1][0] - e[0][0] >= 6 * t, 'signal free time'
        e = e[1:]
    assert not e


@cocotb.test()
async def cross_rc6_rx_recovers(dut):
    """Frames only 7t apart, all zeros and all ones, a leader alone, a frame
    cut inside the header and one inside the data, a spike: every good frame
    is read."""
    r = rng('rc6 rx')
    b = Bench(dut, await reset(dut), scale=400)
    pin = ui(0)
    b.drive(pin, 1)
    await b.load(0, 'ir_rc6/ir_rc6_rx.cham', t / 8, ins=[pin], out_right=False,
                 in_right=False)
    await b.start(0)
    await b.wait(20 * t)
    b.words = []

    async def collect():
        while True:
            b.words += await b.get(0, 1, timeout=1e9)

    reader = cocotb.start_soon(collect())

    async def send(seq, gap=7, scale=1.0):
        for v, n in seq:
            b.drive(pin, 1 - v)
            await b.wait(n * t * scale)
        b.drive(pin, 1)
        await b.wait(gap * t)

    good = [(0, 0, 0, 16), (0, 1, 0xFFFF, 16), (0, 0, r.getrandbits(16), 16),
            (6, 1, r.getrandbits(24), 24), (0, 1, r.getrandbits(16), 16),
            (3, 0, r.getrandbits(8), 8)]
    await send(levels(*good[0]), scale=1.04)
    await send(levels(*good[1]), scale=0.96)
    await send([(1, 6)])                         # a leader mark alone
    await send(levels(*good[2]))
    await send(levels(0, 0, 0x1234, 16)[:5])     # cut in the header
    await send(levels(*good[3]))
    await send(levels(0, 0, 0x5555, 16)[:15], gap=20)    # cut in the data
    await send(levels(*good[4]))
    await send([(1, 0.1)])
    await send(levels(*good[5]), gap=60)
    reader.cancel()
    pairs = list(zip(b.words[::2], b.words[1::2]))
    fine = [(s >> 1 & 7, s & 1, d, s >> 8 & 0x3F) for d, s in pairs if not s >> 15 & 1]
    assert fine == good, [(hex(d), hex(s)) for d, s in pairs]


@cocotb.test()
async def cross_rc6_rx_soon_after_cut(dut):
    """A frame that breaks off inside the data, 7t of silence, and a good
    frame. In the longer test above the host is still reading at that point
    (400 times the real rate), so it leaves 20t there."""
    r = rng('rc6 rx')
    b = Bench(dut, await reset(dut), scale=400)
    pin = ui(0)
    b.drive(pin, 1)
    await b.load(0, 'ir_rc6/ir_rc6_rx.cham', t / 8, ins=[pin], out_right=False,
                 in_right=False)
    await b.start(0)
    await b.wait(20 * t)
    b.words = []

    async def collect():
        while True:
            b.words += await b.get(0, 1, timeout=1e9)

    reader = cocotb.start_soon(collect())

    async def send(seq, gap=7, scale=1.0):
        for v, n in seq:
            b.drive(pin, 1 - v)
            await b.wait(n * t * scale)
        b.drive(pin, 1)
        await b.wait(gap * t)

    good = [(0, 1, r.getrandbits(16), 16)]
    await send(levels(0, 0, 0x5555, 16)[:15], gap=7)
    await send(levels(*good[0]), gap=60)
    reader.cancel()
    pairs = list(zip(b.words[::2], b.words[1::2]))
    fine = [(s >> 1 & 7, s & 1, d, s >> 8 & 0x3F) for d, s in pairs if not s >> 15 & 1]
    assert fine == good, [(hex(d), hex(s)) for d, s in pairs]
