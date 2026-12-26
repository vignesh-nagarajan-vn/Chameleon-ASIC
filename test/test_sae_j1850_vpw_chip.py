"""SAE J1850 VPW node through the Tiny Tapeout pins (sealed list #30), at 15
times the nominal 10.4 kbit/s.

Engine 0 transmits (uo_out[0], 1 = active) and engine 1 receives; both read
the bus on ui_in[0]. The bench is the bus: active if any node drives it. The
second node is written from the standard's symbol table: SOF active 200 us;
passive 0 and active 1 are 64 us, passive 1 and active 0 are 128 us; the
frame ends with 280 us of passive bus and the next starts after 300 us."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'sae_j1850_vpw'
FOLDER = os.path.join(ROOT, 'programs', 'sae_j1850_vpw')
SPEEDUP = 15
DIV = 0x200                 # one tick, 2 us nominal, is 8 clocks
STEP = 4                    # clocks per sample
US = 4 / STEP               # samples per nominal us (4 clocks)
SENT, LOST, LATE = 1, 0, 2
GOOD, BAD, BREAK = 0x101, 0x100, 0x102


def crc8(data):
    """SAE J1850 CRC: x^8 + x^4 + x^3 + x^2 + 1, start 0xFF, inverted."""
    reg = 0xFF
    for byte in data:
        for i in range(7, -1, -1):
            top = reg >> 7 ^ (byte >> i & 1)
            reg = (reg << 1 & 0xFF) ^ (0x1D if top else 0)
    return reg ^ 0xFF


def with_crc(data):
    return list(data) + [crc8(data)]


def symbols(data, short=64, long=128, sof=200):
    """[(level, us)] of the bytes as they are, CRC byte included."""
    out, level = [(1, sof)], 0
    for byte in data:
        for i in range(7, -1, -1):
            bit = byte >> i & 1
            out.append((level, short if bit == level else long))
            level ^= 1
    return out


def tx_words(data):
    return [b << 24 | int(i == len(data) - 1) for i, b in enumerate(data)]


class Bench:
    async def start(self, dut, delay=0):
        """`delay` is the way through a transceiver and back, in us."""
        self.dut, self.other, self.samples = dut, 0, []
        self.delay = [0] * round(delay * US)
        self.spi = spi = await reset(dut)
        self.frames, self.words, self.todo, self.results = [], [], [], []
        base = 0
        for e, name in enumerate(['tx', 'rx']):
            prog = asm.assemble_file(
                os.path.join(FOLDER, 'sae_j1850_vpw_%s.cham' % name), base=base)[0]
            base += len(prog.words)
            await spi.write(prog.base, prog.words)
            await spi.write(host.engine_addr(e, host.CFG0), host.cfg_words(
                prog.config(), DIV, out_right=False, in_right=False,
                autopush=e == 1, push_bits=8 if e else 32))
            await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
        await ClockCycles(dut.clk, 40)
        self.tasks = [cocotb.start_soon(self._bus()), cocotb.start_soon(self._host())]
        return self

    async def _bus(self):
        while True:
            await ClockCycles(self.dut.clk, STEP, rising=False)
            v = int(self.dut.uo_out.value) & 1 | self.other
            self.samples.append(v)
            self.delay.append(v)
            self.spi._pin(0, self.delay.pop(0))

    async def _host(self):
        """The only user of the SPI port: keeps both FIFOs of the transmitter
        and the receiver moving, as many words at once as there are."""
        spi, addr = self.spi, host.engine_addr
        while True:
            n = (await spi.read(addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
            for w in await spi.read(addr(1, host.RX_FIFO), n) if n else []:
                if w >> 8:
                    self.frames.append((self.words, w))
                    self.words = []
                else:
                    self.words.append(w)
            status = (await spi.read(addr(0, host.FIFO_STATUS)))[0]
            if status >> 2 & 3:
                self.results += await spi.read(addr(0, host.RX_FIFO))
            n = 2 - (status & 3)
            if n and self.todo:
                part, self.todo = self.todo[:n], self.todo[n:]
                await spi.write(addr(0, host.TX_FIFO), part)

    def send(self, data):
        self.todo += tx_words(data)

    async def until(self, ready, us=12_000):
        for _ in range(us // 20):
            if ready():
                return
            await self.wait_us(20)
        raise AssertionError('timeout: %s %s' % (self.frames, self.results))

    async def result(self):
        """The transmitter's next status word."""
        await self.until(lambda: self.results)
        return self.results.pop(0)

    async def received(self, n):
        """All frames so far, once there are n."""
        await self.until(lambda: len(self.frames) >= n)
        return self.frames

    async def wait_us(self, us):
        await ClockCycles(self.dut.clk, round(us * US * STEP))

    async def node(self, syms):
        """The second node sends symbols, open loop."""
        for level, us in syms:
            self.other = level
            await self.wait_us(us)
        self.other = 0

    def stop(self):
        for t in self.tasks:
            t.cancel()


def runs(samples):
    out, start = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[start]:
            out.append((samples[start], (k - start) / US))
            start = k
    return out


def check_symbols(samples, frames):
    """Every symbol on the bus within 3 us, and 300 us between frames."""
    got = runs(samples)[1:]             # from the first SOF
    for n, data in enumerate(frames):
        want = symbols(data)
        for (level, us), (wl, wus) in zip(got, want):
            assert level == wl and abs(us - wus) <= 3, (level, us, wl, wus)
        assert len(got) > len(want)
        level, gap = got[len(want)]
        assert level == 0 and (gap >= 300 or n == len(frames) - 1), gap
        got = got[len(want) + 1:]
    assert not got, 'more on the bus: %s' % got[:4]


def sigrok(samples, speed=1):
    """The decoder's frames as byte lists. speed 4 gives it the same samples
    as if the ticks were four times as fast: the 41.6 kbit/s mode."""
    tail = [0] * round(400 * US) + [1] * 40 + [0] * 40
    out = oracle.decode(SIGROK_ID, samples + tail, CLOCK_HZ / STEP / SPEEDUP * speed,
                        {'data': 0}, annotations=True)
    frames = []
    for _, _, (ann, texts) in out:
        if texts[0] == '%dX SOF' % speed:
            frames.append([])
        elif ann == 3:
            frames[-1].append(int(texts[0], 16))
    return frames


@cocotb.test(skip=oracle is None)
async def chip_j1850_frames(dut):
    """Three frames queued without a pause: an OBD request, the shortest
    possible one with the extreme bytes, and seeded random data."""
    rng = random.Random(1850)
    frames = [[0x68, 0x6A, 0xF1, 0x01, 0x00], [0xFF, 0x00],
              [rng.randrange(256) for _ in range(7)]]
    b = await Bench().start(dut)

    for f in frames:
        b.send(f)
    for _ in frames:
        assert await b.result() == SENT
    await b.received(len(frames))
    await b.wait_us(400)
    b.stop()
    full = [with_crc(f) for f in frames]
    assert full[0][-1] == 0x17
    assert b.frames == [(f, GOOD) for f in full], b.frames
    check_symbols(b.samples, full)
    assert sigrok(b.samples) == full
    assert sigrok(b.samples, speed=4) == full


@cocotb.test(skip=oracle is None)
async def chip_j1850_arbitration(dut):
    """Another node starts with the chip. It wins on a passive symbol (its 0
    is shorter), then on an active one (its 0 is longer), with a clock 2 %
    fast and 2 % slow. Its frame must arrive whole. Then the chip sends its
    frame again."""
    mine = [0x68, 0x6A, 0xF1, 0x3F]
    b = await Bench().start(dut)
    winners = []
    for other, clock in (([0x48, 0x6B, 0x10, 0x41], 0.98), ([0x28, 0x1B, 0x10], 1.02)):
        b.samples.clear()
        b.send(mine)
        while not b.samples or not b.samples[-1]:
            await ClockCycles(dut.clk, STEP)
        full = with_crc(other)
        winners.append(full)
        await b.wait_us(6)
        await b.node([(lv, us * clock) for lv, us in symbols(full)])
        assert await b.result() == LOST
        await b.received(len(winners))
        assert b.frames[-1] == (full, GOOD), b.frames
        await b.wait_us(60)
        assert sigrok(b.samples) == [full]
    b.samples.clear()
    b.send(mine)
    assert await b.result() == SENT
    await b.received(3)
    await b.wait_us(200)
    b.stop()
    full = with_crc(mine)
    assert b.frames == [(w, GOOD) for w in winners] + [(full, GOOD)]
    check_symbols(b.samples, [full])


@cocotb.test()
async def chip_j1850_receiver_limits(dut):
    """The receiver with symbols at both ends of the standard's transmit
    range, a wrong CRC, a break, and a good frame after each. Then a frame
    whose host is late: the transmitter lets go of the bus and says so."""
    rng = random.Random(30)
    b = await Bench().start(dut)

    async def other(syms):
        await b.node(syms)
        await b.wait_us(320)
    want = []
    for short, long, sof in ((49, 112, 182), (79, 145, 218)):
        f = with_crc([rng.randrange(256) for _ in range(3)])
        await other(symbols(f, short, long, sof))
        want.append((f, GOOD))
    f = with_crc([0x48, 0x6B])
    f[1] ^= 0x04
    await other(symbols(f))
    want.append((f, BAD))
    await other([(1, 400)])
    want.append(([], BREAK))
    f = with_crc([0x3D])
    await other(symbols(f))
    want.append((f, GOOD))
    assert await b.received(len(want)) == want, b.frames
    b.samples.clear()
    b.todo.append(0xA5 << 24)        # not marked as the last
    assert await b.result() == LATE
    assert not b.samples[-1]
    await b.received(len(want) + 1)
    assert b.frames[-1] == ([0xA5], BAD)
    b.send([0xA5, 0x0F])
    assert await b.result() == SENT
    await b.received(len(want) + 2)
    b.stop()
    assert b.frames[-1] == (with_crc([0xA5, 0x0F]), GOOD)


@cocotb.test(skip=oracle is None)
async def chip_j1850_negative(dut):
    """One active symbol of the recording cut from 128 to 64 us: a 0 becomes
    a 1. The decoder must show that bit changed, the CRC must fail and the
    timing check must see it. The clean recording passes all three."""
    data = [0x48, 0x6B, 0x10, 0x41]
    b = await Bench().start(dut)
    b.send(data)
    assert await b.result() == SENT
    await b.wait_us(400)
    b.stop()
    full = with_crc(data)
    check_symbols(b.samples, [full])
    assert sigrok(b.samples) == [full]
    # Bit 5 of the third byte (0x10): active, a 0.
    parts = runs(b.samples)
    k = 1 + 1 + 8 * 2 + 5           # idle, SOF, two bytes, bits 7 to 3
    assert parts[k][0] == 1 and abs(parts[k][1] - 128) <= 3, parts[k]
    at = round(sum(us for _, us in parts[:k]) * US)
    bad = b.samples[:at] + b.samples[at + round(64 * US):]
    got = sigrok(bad)
    assert got == [[0x48, 0x6B, 0x14, 0x41, full[-1]]], got
    assert crc8(got[0][:-1]) != got[0][-1]
    try:
        check_symbols(bad, [full])
    except AssertionError:
        pass
    else:
        raise AssertionError('the timing check missed the short symbol')


@cocotb.test(skip=oracle is None)
async def chip_j1850_transceiver_delay(dut):
    """The input follows the bus 22 us late, as behind a transceiver. Table 3-4
    of the S12BDLC manual has 9 to 24 us. The frames and their times do not
    change. With 26 us the transmitter takes its own edge for another node's
    and gives up: the limit in the README."""
    data = [[0x68, 0x6A, 0xF1, 0x01, 0x00], [0xFF, 0x00]]
    for delay, want in ((22, SENT), (26, LOST)):
        b = await Bench().start(dut, delay)
        for d in data:
            b.send(d)
        for _ in data:
            assert await b.result() == want, delay
        if want == SENT:
            full = [with_crc(d) for d in data]
            await b.received(2)
            assert b.frames == [(f, GOOD) for f in full]
            check_symbols(b.samples, full)
        b.stop()
