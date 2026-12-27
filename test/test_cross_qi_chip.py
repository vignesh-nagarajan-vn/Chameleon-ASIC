"""Cross test of programs/qi (sealed list #3) by a session that has not read
the programs or their first test. Source: general knowledge of the Qi baseline
power profile (2 kHz +- 4 % differential bi-phase, 11 to 25 preamble bits of
1, then start 0, eight data bits LSB first, odd parity and stop 1 per byte,
checksum XOR of header and message). The specification was not opened. Host
words from the README."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng, ui

PIN, IN = bidir(0), ui(0)
SCALE = 46.875
BIT = 500
STOP, LAST, END = 1 << 10, 1 << 11, 0x400


def parity(d):
    return ~bin(d).count('1') & 1


def bits_of(data, stop=1, flip=None):
    """The bits of a packet after its preamble."""
    out_ = []
    for k, d in enumerate(data):
        p = parity(d) ^ (k == flip)
        out_ += [0] + [d >> n & 1 for n in range(8)] + [p, stop]
    return out_


def words(data):
    return [d << 1 | parity(d) << 9 | STOP | LAST * (k == len(data) - 1)
            for k, d in enumerate(data)]


def packet(r, size):
    data = [r.choice((0, 0xFF, r.randrange(256))) for _ in range(size)]
    check = 0
    for d in data:
        check ^= d
    return data + [check]


def packets(edges, slack=30):
    """[(preamble bits, bytes, idle before)] by the rules above."""
    times = [t for t, _ in edges]
    out_, k, last = [], 0, None
    while k < len(times):
        idle = None if last is None else times[k] - last
        bits, t = [], times[k]
        k += 1
        while k < len(times) and times[k] - t < 1.3 * BIT:
            gap = times[k] - t
            if gap < 0.75 * BIT:
                assert abs(gap - BIT / 2) < slack, gap
                assert abs(times[k + 1] - t - BIT) < slack, 'a 1 is two halves'
                bits.append(1)
                t = times[k + 1]
                k += 2
            else:
                assert abs(gap - BIT) < slack, gap
                bits.append(0)
                t = times[k]
                k += 1
        last = t
        ones = bits.index(0)
        # The bit that the last edge begins never ends: a 1 needs its middle.
        body, data = bits[ones:], []
        if len(body) % 11:
            body.append(1)
        assert len(body) % 11 == 0, len(body)
        for n in range(0, len(body), 11):
            b = body[n:n + 11]
            d = sum(v << i for i, v in enumerate(b[1:9]))
            assert b[0] == 0 and b[10] == 1 and b[9] == parity(d), b
            data.append(d)
        out_.append((ones, data, idle))
    return out_


@cocotb.test()
async def cross_qi_send(dut):
    """Packets of 1, 2, 5 and 9 bytes queued together, and one after a pause:
    every edge, 11 to 25 preamble bits, an idle line in between."""
    r = rng('qi send')
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'qi/qi_tx.cham', 25, outs=[PIN], ins=[PIN])
    await b.start(0)
    await b.wait(3000)
    todo = [packet(r, n) for n in (1, 4, 8)] + [[0], packet(r, 1)]
    for data in todo[:4]:
        await b.put(0, words(data))
    await b.wait(60_000)
    await b.put(0, words(todo[4]))
    await b.wait(40_000)
    edges = b.edges(PIN)[1:]
    if edges[0][0] - b.begin < 2500:            # the first level after the start
        edges = edges[1:]
    got = packets(edges)
    assert [d for _, d, _ in got] == todo, got
    assert all(11 <= ones <= 25 for ones, _, _ in got), got
    assert all(idle >= 6900 for _, _, idle in got[1:]), got


@cocotb.test()
async def cross_qi_send_clock(dut):
    """FV-23. Every bit is 500 us long within 4 %. The last preamble bit was
    one tick of 25 us longer, 525 us."""
    r = rng('qi clock')
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'qi/qi_tx.cham', 25, outs=[PIN], ins=[PIN])
    await b.start(0)
    await b.wait(3000)
    data = packet(r, 2)
    await b.put(0, words(data))
    await b.wait(35_000)
    assert [d for _, d, _ in packets(b.edges(PIN)[1:], slack=20)] == [data]


class Sender:
    def __init__(self, b, rate=1.0, jitter=None, duty=0.5):
        self.b, self.bit, self.jitter, self.duty, self.level = b, BIT / rate, jitter, duty, 0

    def flip(self):
        self.level ^= 1
        self.b.drive(IN, self.level)

    async def wait(self, us):
        await self.b.wait(us + (self.jitter.uniform(-12, 12) if self.jitter else 0))

    async def send(self, bits, preamble=11, lost=False):
        """lost: the first transition does not show on the line."""
        for k, v in enumerate([1] * preamble + bits):
            if k or not lost:
                self.flip()
            if v:
                await self.wait(self.bit * self.duty)
                self.flip()
                await self.wait(self.bit * (1 - self.duty))
            else:
                await self.wait(self.bit)
        self.flip()                             # the end of the last bit


async def receiver(dut, idle=0):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(IN, idle)
    await b.load(1, 'qi/qi_rx.cham', 6.25, ins=[IN])
    await b.start(1)
    await b.wait(2000)
    return b


def expect(data, stop=1, flip=None):
    return [d | (parity(d) ^ (k == flip)) << 8 | stop << 9 for k, d in enumerate(data)] + [END]


@cocotb.test()
async def cross_qi_receive(dut):
    """Preambles of 11 and 25 bits, bit clocks 4 % off with jitter, a duty
    cycle of 45 and 55 %, wrong parity in one byte and a wrong stop bit."""
    r = rng('qi receive')
    b = await receiver(dut)
    s = Sender(b)
    for rate, preamble, jitter, duty, flip in ((1.04, 11, r, .5, None), (0.96, 25, r, .5, None),
                                               (1, 11, None, .45, None), (1, 18, None, .55, 1),
                                               (1.04, 25, None, .5, None)):
        s.bit, s.jitter, s.duty = BIT / rate, jitter, duty
        data = packet(r, r.choice((1, 3)))
        got = []

        async def collect():
            got.extend(await b.get(1, len(data) + 1, 60_000))
        task = cocotb.start_soon(collect())
        await s.send(bits_of(data, flip=flip), preamble)
        await b.wait(5000)
        await task
        assert got == expect(data, flip=flip), (rate, preamble, duty, [hex(g) for g in got])
    await s.send(bits_of([0x55], stop=0))
    await b.wait(5000)
    got = await b.get(1, 1)
    assert got[0] & 0x2FF == 0x55, hex(got[0])  # stop bit 0 shown in bit 9


@cocotb.test()
async def cross_qi_receive_disturbed(dut):
    """What a coil makes between packets: single edges, short pulses, a few
    bits of 1 that never become a packet, a packet cut in a byte. The next
    packet is whole."""
    r = rng('qi disturbed')
    b = await receiver(dut)
    s = Sender(b)
    for kind in ('edge', 'pulse', 'ones', 'cut', 'zeros'):
        if kind == 'edge':
            s.flip()
        elif kind == 'pulse':
            for _ in range(4):
                s.flip()
                await b.wait(40)
        elif kind == 'ones':
            await s.send([], preamble=7)
        elif kind == 'cut':
            await s.send(bits_of([0x5A, 0xC3])[:16])
        else:
            await s.send([0, 0, 0], preamble=0)
        await b.wait(7000)
        rest = []
        while await b.rx_level(1):
            rest += await b.get(1, 1)
        assert not rest or rest[-1] == END, (kind, rest)
        data, got = packet(r, 1), []

        async def collect():
            got.extend(await b.get(1, 3, 30_000))
        task = cocotb.start_soon(collect())
        await s.send(bits_of(data))
        await task
        assert got == expect(data), (kind, [hex(g) for g in got])
        await b.wait(7000)


@cocotb.test()
async def cross_qi_receive_first_edge_lost(dut):
    """FV-77. In a recording of a Nexus 5 many preambles have an odd number of
    edges. The receiver then took the middle of each 1 for its start and never
    saw the start bit."""
    r = rng('qi lost')
    b = await receiver(dut)
    s = Sender(b)
    for rate, preamble, lost in ((1, 11, True), (1.04, 18, True), (1, 12, False), (.96, 25, True)):
        s.bit = BIT / rate
        data = packet(r, 2)
        task = cocotb.start_soon(b.get(1, len(data) + 1, 60_000))
        await s.send(bits_of(data), preamble, lost)
        await b.wait(5000)
        assert await task == expect(data), (rate, lost)


@cocotb.test()
async def cross_qi_receive_long_halves(dut):
    """FV-77. A Samsung receiver in another recording has bits of 564 us, and first halves
    of up to 348 us. The program looked for the second transition of a 1
    during 337 us only."""
    r = rng('qi long')
    b = await receiver(dut)
    s = Sender(b, 500 / 564, duty=.62)
    for n in range(3):
        data = packet(r, 2)
        task = cocotb.start_soon(b.get(1, len(data) + 1, 60_000))
        await s.send(bits_of(data), 15, lost=n == 1)
        await b.wait(5000)
        assert await task == expect(data), n
