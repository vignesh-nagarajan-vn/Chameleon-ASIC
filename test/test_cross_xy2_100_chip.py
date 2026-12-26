"""Second test of programs/xy2_100. The programs and their first test were not
opened, only the comment blocks at their top (docs/draw/second-tests.md).

There is no public standard. The frame from the README: 20 bits at 2 MHz, the type
001, 16 bits of position with the highest first, even parity. Lines change when
CLK rises and are taken when it falls. SYNC is low in the last bit."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui
from chameleon import host

CLK, SYNC, X, Y = (out(k) for k in range(4))


def axis(position):
    bits = [0, 0, 1] + [position >> 15 - k & 1 for k in range(16)]
    return bits + [sum(bits) & 1]


def words(x, y):
    items = [int(k < 19) | a << 1 | c << 2 for k, (a, c) in enumerate(zip(axis(x), axis(y)))]
    return [sum(v << 3 * i for i, v in enumerate(items[k:k + 10])) for k in (0, 10)]


@cocotb.test()
async def cross_xy2_100_send(dut):
    """New positions at random moments, also two in one frame time. Every frame on
    the wire is one of them, in order, and the clock never stops."""
    b, r = Bench(dut, await reset(dut)), rng('send')
    prog = await b.load(0, 'xy2_100/xy2_100_tx.cham', 1.0714 / 15, outs=[CLK, SYNC, X, Y], out_base=1)
    frames = prog.labels['frames']
    sent = [(0, 0xFFFF)]
    await b.spi.write(frames, words(*sent[0]) * 2)
    await b.start(0)
    await b.wait(25)
    start, buffer = b.us(), 0
    for k in range(14):
        sent.append((r.getrandbits(16), r.getrandbits(16)))
        buffer = 2 - buffer
        await b.spi.write(frames + buffer, words(*sent[-1]))
        await b.put(0, [buffer])
        # The other buffer is free when its last frame has ended
        await b.wait(r.uniform(20, 45))
    rows = [(t / 1e6, v) for t, v in b.trace if t / 1e6 >= start]
    falls, moves, rises = [], [], []
    for (_, x), (t, y) in zip(rows, rows[1:]):
        if (x ^ y) >> CLK & 1:
            (rises if y >> CLK & 1 else falls).append((t, y))
        if (x ^ y) & (1 << SYNC | 1 << X | 1 << Y):
            moves.append(t)
    for a, c in zip(falls, falls[1:]):
        assert abs(c[0] - a[0] - .5) < .04, 'the clock stops at %.2f us' % a[0]
    times = sorted(moves)
    k = 0
    for t, _ in falls:                      # stable around the falling edge
        while k < len(times) and times[k] < t - .15:
            k += 1
        assert k == len(times) or times[k] > t + .15, 'data moves %.2f us from the falling edge' % (times[k] - t)
    pins = [tuple(v >> p & 1 for p in (SYNC, X, Y)) for _, v in falls]
    last = [i for i, p in enumerate(pins) if not p[0]]
    assert {c - a for a, c in zip(last, last[1:])} == {20}
    seen = []
    for i in last[1:]:
        part = pins[i - 19:i + 1]
        pair = tuple(sum(p[n] << 15 - j for j, p in enumerate(part[3:19])) for n in (1, 2))
        for n in 1, 2:
            assert [p[n] for p in part] == axis(pair[n - 1]), 'type or parity'
        if not seen or seen[-1] != pair:
            seen.append(pair)
    assert seen == sent[len(sent) - len(seen):] and len(seen) >= 14, (len(seen), len(sent))


@cocotb.test()
async def cross_xy2_100_receive(dut):
    """Frames at 2 MHz and slower, one and three times."""
    await receive(dut, False)


@cocotb.test(expect_fail=True)      # FV-72
async def cross_xy2_100_receive_cut(dut):
    """The scanner starts in the middle of a frame, and later a frame is cut. SYNC
    marks the end of a frame, so the next one is right."""
    await receive(dut, True)


async def receive(dut, cut):
    b, r = Bench(dut, await reset(dut)), rng('receive')
    pins = [ui(k) for k in range(4)]
    for pin in pins:
        b.drive(pin, 1)
    prog = await b.load(1, 'xy2_100/xy2_100_rx.cham', 1 / 15, base=0x100, ins=pins, in_base=2)
    await b.spi.write(prog.labels['first'], [0, 0])     # a read looks one word ahead
    await b.start(1)
    await b.wait(3)

    async def send(items, bit=.5):
        for sync, x, y in items:
            b.drive(pins[0], 1)
            for pin, level in zip(pins[1:], (sync, x, y)):
                b.drive(pin, level)
            await b.wait(bit / 2)
            b.drive(pins[0], 0)
            await b.wait(bit / 2)

    def items(x, y):
        return [(int(k < 19), a, c) for k, (a, c) in enumerate(zip(axis(x), axis(y)))]

    async def check(x, y):
        """The host after one frame, with a clock that rests."""
        got = []
        while await b.rx_level(1):
            got += await b.get(1, 1)
        assert got, 'no word'
        head = (await b.spi.read(prog.labels['first']))[0]
        pairs = [head >> 2 * k & 3 for k in range(16)] + [got[-1] >> 24 + 2 * k & 3 for k in range(4)]
        assert [p & 1 for p in pairs] == axis(x) and [p >> 1 for p in pairs] == axis(y), ([hex(w) for w in got], hex(head), axis(x), axis(y))
    await send(items(0, 0xFFFF)[9 if cut else 0:])      # it finds the end of a frame first
    await b.wait(4)
    while await b.rx_level(1):
        await b.get(1, 1)
    for k in range(1 if cut else 6):
        x, y = r.getrandbits(16), r.getrandbits(16)
        await send(items(x, y) * (1 if cut else [1, 3][k % 2]), [.5, .5, 1.3][k % 3])
        await b.wait(4)
        await check(x, y)
    await send(items(0x1234, 0xABCD)[7:] if cut else [])
    await send(items(0xFFFF, 1))
    await b.wait(4)
    await check(0xFFFF, 1)
