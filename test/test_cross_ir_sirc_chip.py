"""Cross test of programs/ir_sirc (sealed list #27), written without its
.cham files or its chip test. Source: a search extract of the SB-Projects
page on Sony SIRC (start mark 2.4 ms, spaces 0.6 ms, marks 0.6 and 1.2 ms,
LSB first, 12, 15 or 20 bits, one frame every 45 ms) and general knowledge."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui


T = 600.0
IR = out(0)


def units(value, bits):
    marks = [4] + [2 if value >> k & 1 else 1 for k in range(bits)]
    return [u for m in marks for u in (m, 1)][:-1]


@cocotb.test()
async def cross_sirc_tx_periods(dut):
    """The longest frame there is (20 ones, 64 T) and the shortest, queued:
    45 ms from start to start. A frame queued after a pause starts whole."""
    r = rng('sirc tx')
    b = Bench(dut, await reset(dut), scale=200)
    await b.load(0, 'ir_sirc/ir_sirc_tx.cham', T / 16, outs=[IR])
    await b.start(0)
    late = r.randrange(1 << 15)
    await b.put(0, [0xFFFFF | 19 << 20 | 1 << 25, 0 | 11 << 20])
    await b.wait(75 * T * 3.4)
    await b.put(0, [late | 14 << 20])
    await b.wait(75 * T)
    want = [units(0xFFFFF, 20), units(0xFFFFF, 20), units(0, 12), units(late, 15)]
    e = b.edges(IR)
    e = e[1:] if e[0][1] == 1 else e[2:]
    starts = []
    for frame in want:
        starts.append(e[0][0])
        for k, u in enumerate(frame):
            (t0, level), (t1, _) = e[0], e[1]
            assert level == k % 2 and abs(t1 - t0 - u * T) < 0.1 * T, (k, (t1 - t0) / T)
            e = e[1:]
        e = e[1:]
    assert not e, 'more on the line'
    for a, c in list(zip(starts, starts[1:]))[:2]:
        assert abs(c - a - 45000) < 300, c - a


@cocotb.test()
async def cross_sirc_rx_recovers(dut):
    """A frame that stops after its start mark, one cut inside, a spike in
    the idle time and one inside the gap: each good frame behind them is
    read. Gaps are 11 T, as after the longest frame."""
    r = rng('sirc rx')
    b = Bench(dut, await reset(dut), scale=200)
    pin = ui(0)
    b.drive(pin, 1)
    await b.load(0, 'ir_sirc/ir_sirc_rx.cham', T / 16, ins=[pin])
    await b.start(0)
    await b.wait(20 * T)

    async def send(seq, gap=11, scale=1.0):
        for k, u in enumerate(seq):
            b.drive(pin, k % 2)
            await b.wait(u * T * scale)
        b.drive(pin, 1)
        await b.wait(gap * T)

    good = [(r.randrange(1 << n), n) for n in (20, 12, 15, 12)]
    good.append((0xFFFFF, 20))
    reader = cocotb.start_soon(collect(b))
    await send(units(*good[0]), scale=1.05)
    await send([4])                              # a start mark alone
    await send(units(*good[1]), scale=0.95)
    await send(units(0x5A5, 12)[:9])             # four bits
    await send(units(*good[2]))
    await send([0.1], gap=5)
    await send(units(*good[3]))
    await send(units(*good[4]), gap=30)
    words = await finish(b, reader)
    fine = [(w & 0xFFFFF, w >> 24 & 0x1F) for w in words if not w >> 31]
    assert fine == good, [hex(w) for w in words]


async def collect(b, words=None):
    b.words = []
    while True:
        b.words += await b.get(0, 1, timeout=1e9)


async def finish(b, task):
    await b.wait(20 * T)
    task.cancel()
    return b.words
