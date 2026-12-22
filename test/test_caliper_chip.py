"""Digital caliper 24-bit packets through the chip pins: the caliper and the
reader (sealed list #17).

A real packet takes 8.5 ms and comes every 116 ms. The tests run everything
SCALE times faster: the engine dividers are SCALE times smaller and the
sample rate given to sigrok is SCALE times lower. Times below are in
microseconds of the real protocol."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'caliper'
SCALE = 200
DIV = round(0xFF00 / SCALE)
STEP = 4                                    # clocks per sample
RATE = CLOCK_HZ / STEP / SCALE              # samples per second, real time
US = RATE / 1e6                             # samples per real microsecond
CLK, DATA = 1, 2


def packet(hundredths, inch=False):
    """24 bits: magnitude, sign in bit 20, unit in bit 23."""
    return abs(hundredths) | int(hundredths < 0) << 20 | int(inch) << 23


def reading(bits):
    """The text sigrok shows, from the packet format (1/100 mm, 1/2000 in)."""
    n = (bits & 0xFFFFF) * (-1 if bits >> 20 & 1 else 1)
    return '%sin' % (n / 2000) if bits >> 23 else '%smm' % (n / 100)


def sigrok(samples):
    out = oracle.decode(SIGROK_ID, samples, RATE, {'clk': 0, 'data': 1}, annotations=True)
    return [t[0] for _, _, (a, t) in out if a == 0], [t[0] for _, _, (a, t) in out if a == 1]


async def load(dut, engine, name, **cfg):
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'caliper', name + '.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0), host.cfg_words(prog.config(), DIV, **cfg))
    return spi


async def run_caliper(dut, words, real_ms):
    """Start with two words queued, add the rest as room comes, and return
    the samples of CLK and DATA."""
    spi = await load(dut, 0, 'caliper', out_base=1)
    await spi.write(host.engine_addr(0, host.TX_FIFO), words[:2])
    samples = []

    async def record():
        for _ in range(round(real_ms * 1000 * US)):
            await ClockCycles(dut.clk, STEP, rising=False)
            samples.append(int(dut.uo_out.value) & 3)

    recorder = cocotb.start_soon(record())
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    for w in words[2:]:
        while (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3 == 2:
            await ClockCycles(dut.clk, 500)
        await spi.write(host.engine_addr(0, host.TX_FIFO), [w])
    await recorder
    assert (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0] == 0
    return samples


def packets(samples):
    """An independent reader: (bits, first fall, last rise) of each packet,
    split where CLK is high for 2 ms, with the clock timing checked."""
    falls = [k for k in range(1, len(samples)) if samples[k - 1] & CLK and not samples[k] & CLK]
    out, group = [], []
    for f in falls:
        if group and (f - group[-1]) / US > 2136:
            out.append(group)
            group = []
        group.append(f)
    out.append(group)
    result = []
    for g in out:
        rises = [next(k for k in range(f, len(samples)) if samples[k] & CLK) for f in g]
        for n, (f, r) in enumerate(zip(g, rises)):
            assert abs((r - f) / US - 136) < 30, (r - f) / US
            # DATA is steady from 100 us before to 100 us after the edge.
            around = samples[r - round(100 * US):r + round(100 * US)]
            assert len({s & DATA for s in around}) == 1, 'DATA moved near the edge'
            if n:
                gap = (f - g[n - 1]) / US
                assert abs(gap - (605 if n % 4 == 0 else 272)) < 40, (n, gap)
        bits = sum(bool(samples[r] & DATA) << n for n, r in enumerate(rises))
        result.append((bits, len(g), g[0], rises[-1]))
    return result


@cocotb.test(skip=oracle is None)
async def chip_caliper(dut):
    """Three readings and a repeat: millimetres, negative, inches, and a
    magnitude above 16 bits, with the full 109 ms of quiet time once."""
    rng = random.Random(17)
    a = packet(-rng.randrange(1, 15000))
    b = packet(rng.randrange(1, 12000), inch=True)
    c = packet(rng.randrange(1, 15000))
    samples = await run_caliper(dut, [a | 3 << 24, b | 25 << 24, c | 3 << 24], 187)
    got = packets(samples)
    assert [g[:2] for g in got] == [(a, 24), (b, 24), (c, 24), (c, 24)]
    lengths = [(end - start) / US for _, _, start, end in got]
    assert all(7500 < n < 9000 for n in lengths), lengths
    quiet = [(n[2] - p[3]) / 1000 / US for p, n in zip(got, got[1:])]
    assert all(12 < q < 15 for q in (quiet[0], quiet[2])) and 105 < quiet[1] < 113, quiet
    assert sigrok(samples) == ([reading(v) for v in (a, b, c, c)], ['timeout with 1 bits in buffer'])


@cocotb.test(skip=oracle is None)
async def chip_caliper_negative(dut):
    """A flipped sign bit changes the reading, and a lost clock pulse leaves
    23 bits, which sigrok reports."""
    v = packet(1234)
    samples = await run_caliper(dut, [v | 4 << 24], 13 + 8.5 + 15)
    (bits, _, _, _), = packets(samples)[:1]
    assert bits == v and sigrok(samples)[0] == ['12.34mm']
    rises = [k for k in range(1, len(samples)) if samples[k] & CLK and not samples[k - 1] & CLK][-24:]
    bad = list(samples)
    for k in range(rises[20] - round(100 * US), rises[20] + round(100 * US)):
        bad[k] ^= DATA
    assert sigrok(bad)[0] == ['-12.34mm']
    lost = list(samples)
    for k in range(rises[5] - round(140 * US), rises[5] + 1):
        lost[k] |= CLK
    assert sigrok(lost)[0] == [] and sigrok(lost)[1][-1] == 'timeout with 23 bits in buffer'


class Caliper:
    """A caliper on ui_in[1:0], with its own clock period."""

    def __init__(self, dut, spi):
        self.dut, self.spi, self.samples = dut, spi, []

    async def hold(self, us):
        for _ in range(round(us * US)):
            self.samples.append(self.spi.ui & 3)
            await ClockCycles(self.dut.clk, STEP)

    async def send(self, bits, n=24, half=136, gap=333, quiet=12000):
        for k in range(n):
            self.spi._pin(0, 0)
            self.spi._pin(1, bits >> k & 1)
            await self.hold(half)
            self.spi._pin(0, 1)
            await self.hold(half)
            self.spi._pin(1, not bits >> k & 1)   # wrong between the bits
            if k % 4 == 3:
                await self.hold(gap)
        self.spi._pin(1, 1)
        await self.hold(quiet)


async def start_reader(dut):
    spi = await load(dut, 1, 'caliper_reader', in_base=1)
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    return spi, Caliper(dut, spi)


async def words(spi):
    level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
    return await spi.read(host.engine_addr(1, host.RX_FIFO), level) if level else []


@cocotb.test(skip=oracle is None)
async def chip_caliper_reader(dut):
    """The reader starts in the middle of a packet, skips it, and then reads
    packets from calipers with different clocks."""
    spi, cal = await start_reader(dut)
    rng = random.Random(24)
    await cal.send(0x5A5A5, n=9)              # the end of a packet
    # The first packet has to follow 2 ms of quiet time: the piece above is
    # reported or skipped, but never given as a reading.
    assert all(w >> 24 for w in await words(spi))
    sent = [packet(rng.randrange(-15000, 15000), bool(k & 1)) for k in range(3)] + [0xEFFFFF, 0]
    for k, v in enumerate(sent):
        half, gap = [(136, 333), (150, 305), (100, 200), (136, 333), (260, 600)][k]
        await cal.send(v, half=half, gap=gap)
        assert await words(spi) == [v], (k, hex(v))
    values, warnings = sigrok(cal.samples)
    assert values[:3] == [reading(v) for v in sent[:3]] and len(values) == 5
    assert warnings == ['timeout with 9 bits in buffer']


@cocotb.test(skip=oracle is None)
async def chip_caliper_reader_negative(dut):
    """23 clocks, 25 clocks and a wrong bit are reported, and a good packet
    after each error is read."""
    spi, cal = await start_reader(dut)
    v = packet(-4321)
    await cal.hold(3000)
    await cal.send(v, n=23)
    assert await words(spi) == [0xFFFFFFFF]
    await cal.send(v)
    assert await words(spi) == [v]
    await cal.send(v | 1 << 24, n=25)
    assert await words(spi) == [0xFFFF0000]
    await cal.send(v ^ 4)
    got = await words(spi)
    assert got == [v ^ 4] != [v]
    values, warnings = sigrok(cal.samples)
    assert values == [reading(v), reading(v), reading(v ^ 4)] and values[-1] != reading(v)
    assert warnings == ['timeout with 23 bits in buffer', 'timeout with 1 bits in buffer']
