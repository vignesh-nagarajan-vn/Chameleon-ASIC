"""Cross test of programs/wiegand (sealed list #22) by a session that has not
read the programs or their first test. Source: general knowledge of the 26-bit
format and of the usual timing (pulse 20 to 100 us, interval 0.2 to 20 ms), and
the program's README. No standard was opened."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

SCALE = 100


def with_parity(data, half):
    """Even parity over the first half, odd over the second."""
    d = [data >> k & 1 for k in reversed(range(2 * half))]
    return [sum(d[:half]) % 2] + d + [1 - sum(d[half:]) % 2]


def sent(b):
    """[(start us, bit, width)] of the pulses on both lines."""
    out_ = []
    for pin in (0, 1):
        e = b.edges(out(pin))
        out_ += [(t, pin, u - t) for (t, lv), (u, _) in zip(e, e[1:]) if lv == 0 and t > b.begin]
    return sorted(out_)


@cocotb.test()
async def cross_wiegand_reader(dut):
    """The ends of the card number and of the raw length, queued together."""
    r = rng('wiegand reader')
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'wiegand/wiegand_reader.cham', 20, outs=[out(0), out(1)], out_right=False)
    await b.start(0)
    await b.wait(2000)
    b.begin = b.us()
    todo, want = [], []
    for half, data in ((12, 0), (12, 0xFFFFFF), (12, r.randrange(1 << 24)), (12, 1 << 11),
                       (16, 0xFFFFFFFF), (16, r.randrange(1 << 32))):
        todo += [0x100 | 2 * (half - 1), data << (32 - 2 * half)]
        want.append(with_parity(data, half))
    for n in (1, 32, 2, 31):
        data = r.randrange(1 << n)
        todo += [2 * (n - 1), data << (32 - n)]
        want.append([data >> k & 1 for k in reversed(range(n))])
    await b.put(0, todo)
    await b.wait(140_000)
    frames, last = [], -1e9
    for t, bit, width in sent(b):
        assert 20 <= width <= 100, width
        if t - last > 25_000:
            frames.append([])
        else:
            assert 200 <= t - last <= 20_000 and abs(t - last - 1000) < 21, t - last
        frames[-1].append(bit)
        last = t
    assert frames == want


async def pulse(b, bit, width=60, period=1000):
    b.drive(ui(bit), 0)
    await b.wait(width)
    b.drive(ui(bit), 1)
    await b.wait(period - width)


def words(bits):
    v = int(''.join(map(str, bits)), 2)
    if len(bits) < 32:
        return [0, v, len(bits)]
    rest = len(bits) - 32
    return [v >> rest, v & ((1 << rest) - 1), len(bits)]


async def controller(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(ui(0), 1)
    b.drive(ui(1), 1)
    await b.load(1, 'wiegand/wiegand_controller.cham', 10, ins=[ui(0), ui(1)], in_right=False)
    await b.start(1)
    await b.wait(1000)
    return b


@cocotb.test()
async def cross_wiegand_controller(dut):
    """Lengths from 1 to 63 bits, frames 30 ms apart, seeded values, pulses
    and intervals of a fast and of a slow reader."""
    r = rng('wiegand controller')
    b = await controller(dut)
    want, got = [], cocotb.start_soon(b.get(1, 27, 1e6))
    for n, width, period in ((1, 60, 1000), (26, 20, 200), (31, 100, 2000), (32, 60, 1000),
                             (33, 50, 500), (37, 100, 2000), (63, 40, 400), (62, 20, 250),
                             (26, 100, 3000)):
        bits = [r.randrange(2) for _ in range(n)]
        for bit in bits:
            await pulse(b, bit, width, period)
        await b.wait(30_000)
        want += words(bits)
    got = await got
    assert got == want, [(k, g, w) for k, (g, w) in enumerate(zip(got, want)) if g != w]


@cocotb.test()
async def cross_wiegand_64_bits(dut):
    """FV-13. The README allows frames of up to 64 bits, with the
    first 32 in one word and the others in the next. In a frame of 64 bits at
    the nominal timing the 33rd bit read 0."""
    b = await controller(dut)
    bits = [1] * 64
    for bit in bits:
        await pulse(b, bit)
    await b.wait(27_000)
    got = await b.get(1, 3, 20_000)
    dut._log.info('64 ones: %s', [hex(w) for w in got])
    assert got == words(bits)


@cocotb.test()
async def cross_wiegand_recovers(dut):
    """A frame that breaks off is reported with its length. A short of both
    lines, a line held low for 40 ms and too many bits do not touch the next
    frame, and none of them is reported as a good 26-bit frame."""
    r = rng('wiegand faults')
    b = await controller(dut)
    good = with_parity(r.randrange(1 << 24), 12)

    async def frame(bits):
        for bit in bits:
            await pulse(b, bit)

    async def short():
        for p in (0, 1):
            b.drive(ui(p), 0)
        await b.wait(100)
        for p in (0, 1):
            b.drive(ui(p), 1)
        await b.wait(900)

    async def drain():
        got = []
        while await b.rx_level(1):
            got += await b.get(1, 3)
        return got

    async def fault(k):
        await frame(good[:9])
        if k == 1:
            await short()
            await frame(good[9:])
        elif k == 2:
            await pulse(b, 0, 40_000, 41_000)
            await frame(good[10:])
        elif k == 3:
            await frame([1] * 61)
    for k in range(4):
        await fault(k)
        reading = cocotb.start_soon(b.wait(40_000))
        await b.wait(27_000)
        got = await drain()
        await reading
        got += await drain()
        if k == 0:
            assert got == words(good[:9]), got
        else:
            assert all(c & 0x7FFF != 26 or c >> 15 for c in got[2::3]), (k, got)
        await frame(good)
        await b.wait(27_000)
        assert await b.get(1, 3, 20_000) == words(good), k


@cocotb.test()
async def cross_wiegand_glitch(dut):
    """A spike of 1 us on an idle line is no pulse: the next frame has 26
    bits. (The README accepts pulses of 20 us or more.)"""
    b = await controller(dut)
    good = with_parity(0x123456, 12)
    await pulse(b, 1, 1, 5000)
    for bit in good:
        await pulse(b, bit)
    await b.wait(27_000)
    assert await b.get(1, 3, 20_000) == words(good)


# Added with the fix, by a session that had read the program.
@cocotb.test()
async def cross_wiegand_64_bits_fast(dut):
    """FV-13 at the ends of the timing range: 64 random bits with 200 us
    between them, in pulses of 100 us and of 20 us."""
    r = rng('wiegand 64')
    b = await controller(dut)
    for width in (100, 20):
        bits = [r.randrange(2) for _ in range(64)]
        for bit in bits:
            await pulse(b, bit, width, 200)
        await b.wait(27_000)
        got = await b.get(1, 3, 20_000)
        assert got == words(bits), (width, [hex(w) for w in got])
