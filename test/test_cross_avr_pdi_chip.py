"""Cross test of programs/avr_pdi, written without reading the program or its
first test (docs/prereg/cross-test-brief.md). Source: general knowledge of the
PDI chapter of the Atmel XMEGA manual, a search extract that gives the BREAK and
frame format, and the program's README. The manual was not opened."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng

CLK, DATA = bidir(0), bidir(1)
NO_ANSWER = 0xFFFFFFFF


def frame(byte, flip=False):
    d = [byte >> i & 1 for i in range(8)]
    return [0] + d + [sum(d) % 2 ^ flip, 1, 1]


def tx(bits, receive=0):
    return len(bits) - 1 | receive << 5 | sum(x << i for i, x in enumerate(bits)) << 13


def seen(byte):
    return byte | (bin(byte).count('1') & 1) << 8 | 1 << 9


class Device:
    """The target side of the wire: takes frames at rising CLK edges and
    sends line bits, one per falling edge. `answers[n]` is sent after frame
    n; a None in it leaves the line alone for one bit."""

    def __init__(self, b, answers):
        self.b, self.answers, self.frames, self.errors = b, answers, [], []
        self.gaps, self.fights = [], 0

    async def run(self):
        b, bits, out_, idle = self.b, None, [], 0
        await b.until(CLK, 0)
        while True:
            await b.until(CLK, 0)
            if out_:
                b.drive(DATA, out_.pop(0))
                busy = True
            else:
                b.drive(DATA, None)
                busy = False
            await b.until(CLK, 1)
            if busy or out_:
                self.fights += busy and int(b.dut.uio_oe.value) >> 1 & 1
                continue
            v = b.pin(DATA)
            if bits is None:
                if v:
                    idle += 1
                else:
                    self.gaps.append(idle)
                    bits, idle = [0], 0
                continue
            bits.append(v)
            if len(bits) == 12:
                byte = sum(x << i for i, x in enumerate(bits[1:9]))
                if not any(bits):
                    self.frames.append('BREAK')
                else:
                    self.frames.append(byte)
                    if bits != frame(byte):
                        self.errors.append(bits)
                out_ = list(self.answers.get(len(self.frames), []))
                bits = None


@cocotb.test()
async def cross_pdi_programmer_answers(dut):
    """Requests queued without a pause: an answer after the shortest guard time
    of 2 bits, one with idle bits between its frames, an answer that stops
    after one of two bytes, and a normal request after that."""
    r = rng('programmer')
    b = Bench(dut, await reset(dut), od=[DATA])      # DATA has a pull-up
    x = [r.randrange(256) for _ in range(6)]
    guard = [None] * 2
    dev = Device(b, {1: guard + frame(x[0]),
                     3: [None] * 40 + frame(x[1]) + [1] * 5 + frame(x[2]),
                     4: guard + frame(x[3]), 5: guard + frame(x[4])})
    cocotb.start_soon(dev.run())
    await b.load(1, 'avr_pdi/pdi_programmer.cham', 0.25, outs=[CLK, DATA], ins=[CLK, DATA],
                 side_base=0, out_base=1, in_base=1)
    await b.start(1)
    words = [tx(frame(0x80), 1), tx(frame(0xC2)), tx(frame(x[5]), 2), tx(frame(0x24), 2),
             tx(frame(0x81), 1), tx([0] * 12 + [1]), tx(frame(0xE0))]
    cocotb.start_soon(b.put(1, words))
    got = await b.get(1, 6, timeout=2000)
    assert got == [seen(x[0]), seen(x[1]), seen(x[2]), seen(x[3]), NO_ANSWER, seen(x[4])], got
    await b.wait(60)
    assert dev.frames == [0x80, 0xC2, x[5], 0x24, 0x81, 'BREAK', 0xE0], dev.frames
    assert dev.errors == [] and dev.fights == 0
    assert dev.gaps[0] >= 16, dev.gaps
    # CLK must not stop: PDI switches itself off after 100 us.
    first = b.edges(CLK)
    assert max(w for _, w in b.pulses(CLK, first[-40][0])) < 1


class Controller:
    def __init__(self, b):
        self.b, self.half = b, 0.5
        b.drive(CLK, 1)
        b.drive(DATA, None)

    async def bit(self, v, stretch=0):
        """One clock; returns DATA at the rising edge. v None: released."""
        b = self.b
        b.drive(CLK, 0)
        b.drive(DATA, v)
        await b.wait(self.half + stretch)
        got = b.pin(DATA)
        b.drive(CLK, 1)
        await b.wait(self.half)
        return got

    async def send(self, bits):
        for v in bits:
            await self.bit(v)

    async def enable(self):
        self.b.drive(DATA, 1)
        await self.b.wait(5)
        await self.send([1] * 20)


@cocotb.test()
async def cross_pdi_target_faults(dut):
    """The target side: slow and fast clocks, CLK held for 60 us inside a
    frame, a frame cut off by a stopped clock, a BREAK in the middle of a
    frame, wrong parity, and an answer read back after each kind of fault."""
    r = rng('target')
    b = Bench(dut, await reset(dut), od=[DATA])
    c = Controller(b)
    await b.load(1, 'avr_pdi/pdi_target.cham', 0.0666667, outs=[None, DATA], ins=[CLK, DATA],
                 out_base=1, in_base=1)
    await b.start(1)
    await c.enable()
    assert await b.get(1, 1, 2000) == [0x400]

    async def works():
        v, w = r.randrange(256), r.randrange(256)
        await c.send(frame(v))
        assert await b.get(1, 1, 2000) == [seen(v)]
        await b.put(1, [sum(x << i for i, x in enumerate(frame(w)))])
        got = [await c.bit(None) for _ in range(30)]
        assert 0 in got, 'no answer'
        k = got.index(0)
        assert got[k:k + 12] == frame(w), got
        assert all(got[k + 12:])

    for half in (0.5, 0.35, 4.0):            # 1 MHz, 1.4 MHz, 125 kHz
        c.half = half
        await works()
    c.half = 0.5
    v = r.randrange(256)
    for k, x in enumerate(frame(v)):
        await c.bit(x, stretch=60 if k == 5 else 0)
    assert await b.get(1, 1, 2000) == [seen(v)]
    v = r.randrange(256)
    await c.send(frame(v, flip=True) + [1])
    assert await b.get(1, 1, 2000) == [seen(v) ^ 0x100]

    # The clock stops in the middle of a frame.
    await c.send(frame(0x55)[:6])
    b.drive(DATA, 1)
    await b.wait(150)
    assert await b.get(1, 1, 2000) == [0x800]
    await c.enable()
    assert await b.get(1, 1, 2000) == [0x400]
    await works()

    # A BREAK can come at any point: 5 bits of a frame, then two BREAKs.
    await c.send(frame(0xFF)[:5] + [0] * 12 + [1] + [0] * 12 + [1] * 4)
    got = []
    await b.wait(5)
    while await b.rx_level(1):
        got += await b.get(1, 1)
    assert got and got[-1] == 0, got
    await works()
