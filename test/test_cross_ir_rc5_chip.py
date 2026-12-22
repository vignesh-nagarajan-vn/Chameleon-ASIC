"""Cross test of programs/ir_rc5 (sealed list #21), written without reading
the program or its first test.

Source: the RC-5 page of SB-Projects (San Bergmans), opened: 14 bits of
1.778 ms, 1 = burst in the second half, two start bits, S2 the inverse of
command bit 6 in extended RC-5, toggle, address and command MSB first, a held
key repeated every 114 ms with the same toggle bit. No Philips document was
opened. The host words are those of the README."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

HALF, SCALE = 889, 500
RX = ui(0)


def host_word(addr, cmd, toggle):
    return cmd & 63 | addr << 6 | toggle << 11 | (not cmd >> 6) << 12


def halves(word):
    """28 half bits, 0 = burst: S1, S2, toggle, address, command."""
    seq = []
    for v in [1] + [word >> k & 1 for k in range(12, -1, -1)]:
        seq += [1, 0] if v else [0, 1]
    return seq


@cocotb.test()
async def cross_ir_rc5_tx(dut):
    """A held key, then two other keys queued behind it."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'ir_rc5/rc5_tx.cham', HALF / 16, outs=[out(0)],
                 out_right=False, in_right=False)
    await b.start(0)
    keys = [(host_word(5, 0x35, 1), 2), (host_word(0, 0, 0), 0), (host_word(31, 127, 1), 1)]
    await b.put(0, [w | n << 24 for w, n in keys])
    await b.wait(6 * 116000)
    e = b.edges(out(0))
    starts, last = [], -1e9
    for t, lv in e[1:]:
        if not lv and t - last > 30 * HALF:
            starts.append(t - HALF)             # the first half of S1 is idle
            last = t
    want = [w for w, n in keys for _ in range(n + 1)]
    assert len(starts) == len(want), (len(starts), len(want))
    for t0, word in zip(starts, want):
        got = [[lv for t, lv in e if t <= t0 + (k + .5) * HALF][-1] for k in range(28)]
        assert got == halves(word), (hex(word), got)
        assert all(abs((t - t0) / HALF - round((t - t0) / HALF)) < .1
                   for t, _ in e if t0 < t < t0 + 28.5 * HALF)
    for a, c in zip(starts, starts[1:]):
        assert abs(c - a - 114000) < 1500, c - a


async def receiver(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 1)
    await b.load(0, 'ir_rc5/rc5_rx.cham', HALF / 16, ins=[RX],
                 out_right=False, in_right=False)
    await b.start(0)
    await b.wait(5000)
    return b


async def play(b, seq, half=HALF, gap=20000):
    for lv in seq:
        b.drive(RX, lv)
        await b.wait(half)
    b.drive(RX, 1)
    await b.wait(gap)


@cocotb.test()
async def cross_ir_rc5_rx_keys(dut):
    """Limit values and random keys, remotes 8 % slow and fast by turns, bursts
    that an infrared module makes 15 % longer than the pauses."""
    b, r = await receiver(dut), rng('cross rc5')
    keys = [(0, 0, 0), (31, 127, 1), (0, 64, 1), (31, 63, 0)]
    keys += [(r.randrange(32), r.randrange(128), r.randrange(2)) for _ in range(8)]
    for n, k in enumerate(keys):
        word = host_word(*k)
        task = cocotb.start_soon(play(b, halves(word), HALF * (1.08, .92, 1)[n % 3]))
        got = await b.get(0, 1, 60000)
        await task
        assert got == [word | 1 << 13], (k, hex(got[0]))
    word = host_word(21, 42, 1)

    async def lopsided():
        e = halves(word)
        for k, lv in enumerate(e):
            b.drive(RX, lv)
            prev = e[k - 1] if k else 1
            nxt = e[k + 1] if k < 27 else 1
            late = .15 * HALF                  # each burst ends late
            await b.wait(HALF + (late if lv == 0 and nxt == 1 else 0)
                         - (late if lv == 1 and prev == 0 else 0))
        b.drive(RX, 1)
        await b.wait(20000)
    task = cocotb.start_soon(lopsided())
    got = await b.get(0, 1, 60000)
    await task
    assert got == [word | 1 << 13], hex(got[0])
    assert not await b.rx_level(0)


@cocotb.test()
async def cross_ir_rc5_rx_after_noise(dut):
    """A short noise pulse, a frame cut in its address and a long burst. None
    gives a good word, and the frame 20 ms later is read."""
    b = await receiver(dut)
    word = host_word(17, 0x2C, 0)
    for name, noise in (('pulse', [(0, 60)]), ('cut', None), ('burst', [(0, 9000)]),
                        ('pulses', [(0, 60), (1, 300)] * 6)):
        async def both():
            if noise is None:
                await play(b, halves(word)[:11])
            else:
                for lv, us in noise:
                    b.drive(RX, lv)
                    await b.wait(us)
                await play(b, [])
            await play(b, halves(word))
        task = cocotb.start_soon(both())
        got = []
        while not task.done() or await b.rx_level(0):
            got += await b.get(0, await b.rx_level(0))
        assert [w for w in got if not w >> 15 & 1] == [word | 1 << 13], (
            name, [hex(w) for w in got])
