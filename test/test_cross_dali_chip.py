"""Cross test of programs/dali (sealed list #32) by a session that has not
read the programs or their first test. Source: general knowledge of IEC
62386-101 and -102, first edition: Te 416.67 us +- 10 %, start bit 1 sent low
then high, MSB first, two stop bits of idle, the answer 7 to 22 Te after a
forward frame, 22 Te or more before the next one. The standard was not
opened. Host words from the README."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

TE = 1e6 / 2400
SCALE = 64
RX, TX = ui(0), out(0)
NO_ANSWER, INVALID, SENT = 0x100, 0x200, 0x300


def halves(value, bits):
    """Levels of the half bits: a 1 is low, then high."""
    seq = [1] + [value >> k & 1 for k in range(bits - 1, -1, -1)]
    return [lv for v in seq for lv in ((0, 1) if v else (1, 0))]


def decode(edges, end):
    """[(value, bits, start, end of the last half bit)] of a line."""
    frames, k = [], 0
    while True:
        while k < len(edges) and edges[k][1]:
            k += 1
        if k >= len(edges):
            return frames
        start, levels = edges[k][0], []
        while True:
            t, lv = edges[k]
            stop = edges[k + 1][0] if k + 1 < len(edges) else end
            n = round((stop - t) / TE)
            k += 1
            if lv and n > 2:
                n = 1 if len(levels) % 2 else 0
                levels += [1] * n
                break
            assert n in (1, 2) and abs((stop - t) / TE - n) < 0.1, (lv, (stop - t) / TE)
            levels += [lv] * n
        pairs = list(zip(levels[::2], levels[1::2]))
        assert all(a != b for a, b in pairs), levels
        bits = [b for _, b in pairs]
        assert bits[0] == 1, 'start bit'
        frames.append((sum(b << i for i, b in enumerate(reversed(bits[1:]))), len(bits) - 1,
                       start, start + len(levels) * TE))


class Partner:
    """The other side of the bus. The bus is the AND of both senders."""

    def __init__(self, b):
        self.b, self.level = b, 1
        self.edges, self.last = [], None
        cocotb.start_soon(self.join())

    async def join(self):
        while True:
            self.b.drive(RX, self.b.pin(TX) & self.level)
            await self.b.changed.wait()

    def set(self, level):
        self.level = level
        self.b.drive(RX, self.b.pin(TX) & level)

    async def send(self, value, bits, te=TE, jitter=None):
        for lv in halves(value, bits):
            self.set(lv)
            await self.b.wait(te * (1 + (jitter.uniform(-.08, .08) if jitter else 0)))
        self.set(1)


async def bench(dut, engine, name):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 1)
    await b.load(engine, 'dali/' + name, TE / 16, outs=[TX], ins=[RX],
                 out_right=False, in_right=False)
    p = Partner(b)
    await b.start(engine)
    await b.wait(40 * TE)
    return b, p


async def quiet(b, pin, te):
    """The end of the next frame: `te` of idle after it."""
    await b.until(pin, 0)
    while True:
        await b.until(pin, 1)
        if await b.until(pin, 0, te * TE) is None:
            return


@cocotb.test()
async def cross_dali_controller(dut):
    """Answers at 7, 14 and 22 Te from gears 10 % slow and fast, no answer,
    and an answer too short. Every frame and every gap on the line."""
    r = rng('dali controller')
    b, p = await bench(dut, 0, 'dali_controller.cham')
    # After the last half bit the line is idle: 4 Te of stop bits, then the wait.
    todo = [(r.randrange(256), 9, 1.1, 8), (0, 21, 1.1, 8), (0xFF, 9, 0.9, 8),
            (0x55, 20, 0.9, 8), (None, 0, 1, 8), (r.randrange(256), 14, 1, 7)]
    frames = []
    for value, wait, te, bits in todo:
        frame = r.randrange(1 << 16)
        frames.append(frame)
        await b.put(0, [frame << 16 | 1 << 15])
        await quiet(b, TX, 4)
        if value is not None:
            await b.wait((wait - 4 + 4) * TE)
            await p.send(value & (1 << bits) - 1, bits, te * TE)
        reply = (await b.get(0, 1))[0]
        assert reply == (NO_ANSWER if value is None else value if bits == 8 else INVALID), (
            value, wait, te, bits, hex(reply))
    got = decode(b.edges(TX)[1:], b.us())
    assert [(v, n) for v, n, _, _ in got] == [(f, 16) for f in frames]
    # A forward frame starts 22 Te or more after the stop bits of the last one.
    bus = [t for t, _ in b.edges(RX)[1:]]
    for _, _, start, _ in got[1:]:
        before = max(t for t in bus if t < start - TE / 2)
        assert (start - before) / TE >= 22, (start - before) / TE


@cocotb.test()
async def cross_dali_controller_busy_bus(dut):
    """Another control device starts first. The chip keeps silent until the
    bus has been idle for 22 Te, and loses nothing."""
    r = rng('dali busy')
    b, p = await bench(dut, 0, 'dali_controller.cham')
    frame = r.randrange(1 << 16)
    p.set(0)
    await b.wait(TE / 2)
    p.set(1)
    await b.put(0, [frame << 16])
    await p.send(r.randrange(1 << 16), 16)
    done = b.us()
    assert await b.get(0, 1) == [SENT]
    got = decode(b.edges(TX)[1:], b.us())
    assert [(v, n) for v, n, _, _ in got] == [(frame, 16)]
    assert got[0][2] - done >= 22 * TE


@cocotb.test()
async def cross_dali_gear(dut):
    """Forward frames with 10 % off and jittered half bits, 22 Te apart,
    between frames of other lengths (8, 15, 17 and 24 bits) and broken ones."""
    r = rng('dali gear')
    b, p = await bench(dut, 1, 'dali_gear.cham')
    for k in range(9):
        kind = ('good', 8, 'good', 17, 'good', 24, 'good', 15, 'good')[k]
        value = r.choice((0, 0xFFFF, 0xAAAA, r.randrange(1 << 16)))
        if kind == 'good':
            await p.send(value, 16, TE * (0.9, 1.1, 1.0)[k // 2 % 3], r if k == 4 else None)
            await b.wait(10 * TE)
            assert await b.get(1, 1) == [value], (k, hex(value))
            await b.wait(12 * TE)
        else:
            await p.send(value, kind)
            await b.wait(26 * TE)
            assert await b.rx_level(1) == 0, ('a frame of %d bits was accepted' % kind)
    assert len(b.edges(TX)) == 1, 'the gear sent something without being told'


@cocotb.test()
async def cross_dali_gear_answer(dut):
    """The answer starts 7 to 22 Te after the stop bits, for a host that is
    quick and one that writes just inside the 14 Te of the README. A silent
    host leaves the bus alone, and an answer that comes too late is not sent
    after the next frame."""
    r = rng('dali answer')
    b, p = await bench(dut, 1, 'dali_gear.cham')
    want, ends = [], []
    for late in (0, 1200, None, 'too late', None, 0):
        value, answer = r.randrange(1 << 16), r.choice((0, 0xFF, r.randrange(256)))
        await p.send(value, 16)
        end = b.us()
        assert await b.get(1, 1) == [value]
        if late == 'too late':
            await b.wait(end + 26 * TE - b.us())
            await b.put(1, [answer << 24])
        elif late is not None:
            await b.wait(late)
            await b.put(1, [answer << 24])
            want.append(answer)
            ends.append(end)
        await b.wait(end + 60 * TE - b.us())
    got = decode(b.edges(TX)[1:], b.us())
    assert [(v, n) for v, n, _, _ in got] == [(a, 8) for a in want]
    for (_, _, start, _), end in zip(got, ends):
        # `end` is the end of the last half bit, 4 Te of stop bits follow.
        assert 7 * TE <= start - end - 4 * TE <= 22 * TE, (start - end) / TE
