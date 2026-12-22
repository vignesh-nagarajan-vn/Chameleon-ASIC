"""Philips RC-6 transmitter and receiver through the Tiny Tapeout pins
(sealed list #35).

Frames repeat every 106.7 ms, so the test runs 400 times faster: t is 1.11 us
instead of 444.4 us. The engine divider and the sample rate given to the
listed sigrok decoder are scaled by the same factor."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles
from cocotb.utils import get_sim_time

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'ir_rc6'
FOLDER = os.path.join(ROOT, 'programs', 'ir_rc6')
SPEED = 400
T = CLOCK_HZ * 16 / 36_000 / SPEED        # clocks
STEP = 2                                  # clocks per recorded sample
DIV = round(T / 4 / 8 * 256)


async def start(dut, name):
    spi = await reset(dut)
    spi._pin(0, 1)
    prog = asm.assemble_file(os.path.join(FOLDER, name + '.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), DIV, out_right=False, in_right=False))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 40)
    return spi


def tx_words(mode, toggle, data, count, repeats=0):
    return [1 << 31 | mode << 28 | toggle << 27 | (count - 1) << 22 | repeats << 14,
            data << (32 - count)]


def rx_words_of(mode, toggle, data, count):
    return [data, toggle | mode << 1 | count << 8]


def fields(mode, toggle, data, count):
    """What sigrok reports: mode, toggle, address, data. In mode 6 a first
    bit of 1 means a 16-bit customer code, else it has 8 bits."""
    size = 16 if mode == 6 and data >> (count - 1) else 8
    return mode, toggle, data >> (count - size), data & ((1 << (count - size)) - 1)


def decoded(samples):
    """[(mode, toggle, address, data)] of every complete frame, from sigrok.
    The address and data stay None if the decoder does not give them."""
    frames, seen = [], set()
    idle = [1] * 600
    # The decoder closes a frame at an edge after the silence.
    for begin, _, (ann, texts) in oracle.decode(SIGROK_ID, idle + samples + idle + [0] * 9 + idle,
                                            CLOCK_HZ / STEP / SPEED, {'ir': 0},
                                            {'polarity': 'active-low'}, annotations=True):
        # It repeats the mode and toggle fields at both edges of the toggle bit.
        if (begin, ann) in seen:
            continue
        seen.add((begin, ann))
        value = texts[0].split(': ')[-1]
        if ann == 3:
            frames.append([int(value), None, None, None])
        elif ann == 4:
            frames[-1][1] = int(value)
        elif ann in (5, 6):
            frames[-1][ann - 3] = int(value, 16)
    return [tuple(f) for f in frames]


def waveform(mode, toggle, data, count):
    """(level, t) pairs of one frame, from the RC-6 description, with equal
    neighbours joined."""
    halves = [(0, 6), (1, 2)]
    bits = [(1, 1)] + [(mode >> i & 1, 1) for i in (2, 1, 0)] + [(toggle, 2)]
    bits += [(data >> i & 1, 1) for i in reversed(range(count))]
    for value, half in bits:
        halves += [(1 - value, half), (value, half)]
    out = []
    for level, n in halves:
        if out and out[-1][0] == level:
            out[-1] = (level, out[-1][1] + n)
        else:
            out.append((level, n))
    return out


def runs(samples):
    """[(level, start, length)] in units of t."""
    out, begin = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[begin]:
            out.append((samples[begin], begin * STEP / T, (k - begin) * STEP / T))
            begin = k
    return out


@cocotb.test(skip=oracle is None)
async def chip_ir_rc6_tx(dut):
    """A mode 0 message with one repeat, and a mode 6A message with 32 bits
    queued behind it."""
    rnd = random.Random(35)
    sent = [(0, 1, rnd.getrandbits(16), 16), (6, 0, 0x800F0000 | rnd.getrandbits(16), 32)]
    spi = await start(dut, 'ir_rc6_tx')
    samples = []

    async def record():
        while True:
            await ClockCycles(dut.clk, STEP, rising=False)
            samples.append(int(dut.uo_out.value) & 1)

    task = cocotb.start_soon(record())
    await spi.write(host.engine_addr(0, host.TX_FIFO), tx_words(*sent[0], repeats=1))
    await ClockCycles(dut.clk, round(30 * T))
    await spi.write(host.engine_addr(0, host.TX_FIFO), tx_words(*sent[1]))
    await ClockCycles(dut.clk, round((2 * 240 + 90 - 30) * T))
    task.cancel()
    order = [sent[0], sent[0], sent[1]]
    got = decoded(samples)
    assert got == [fields(*s) for s in order], got

    line = runs(samples)
    if line[0][0]:
        line = line[1:]
    begins = []
    for s in order:
        begins.append(line[0][1])
        wave = waveform(*s)
        if wave[-1][0]:
            wave.pop()                        # joins the silence
        for want, (level, _, n) in zip(wave, line):
            assert level == want[0] and abs(n - want[1]) < 0.08, (want, n)
        assert line[len(wave)][2] >= 6, 'signal-free time'
        line = line[len(wave) + 1:]
    gaps = [b - a for a, b in zip(begins, begins[1:])]
    assert all(239.8 <= g < 242 for g in gaps), gaps


async def send_to_chip(dut, spi, samples, wave):
    done, t = 0, 0.0
    for level, n in wave:
        spi._pin(0, level)
        t += n * T
        while done < round(t):
            step = min(STEP, round(t) - done)
            await ClockCycles(dut.clk, step)
            done += step
            if step == STEP:
                samples.append(level)


async def rx_words(spi):
    count = (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] >> 2 & 3
    return await spi.read(host.engine_addr(0, host.RX_FIFO), count) if count else []


def skewed(wave, delta, scale):
    """Marks longer by delta t and spaces shorter, and another clock."""
    return [(level, (n - delta if level else n + delta) * scale) for level, n in wave]


@cocotb.test(skip=oracle is None)
async def chip_ir_rc6_rx(dut):
    """Both values of the toggle bit, two modes and four lengths, with edges
    moved by up to 0.2 t and a sender clock up to 4% off."""
    rnd = random.Random(53)
    spi = await start(dut, 'ir_rc6_rx')
    cases = [((0, 0, 0x0000, 16), 0.0, 1.0), ((0, 1, 0xFFFF, 16), 0.2, 1.02),
             ((6, 1, 0x800F0000 | rnd.getrandbits(16), 32), -0.2, 0.96),
             ((6, 0, rnd.getrandbits(23), 24), 0.2, 0.96),
             ((0, 0, rnd.getrandbits(16), 16), -0.2, 1.04)]
    samples = []
    for frame, delta, scale in cases:
        await send_to_chip(dut, spi, samples,
                           skewed(waveform(*frame), delta, scale) + [(1, 8)])
        begin = get_sim_time('ns')
        got = await rx_words(spi)
        assert got == rx_words_of(*frame), [hex(w) for w in got]
        # The line was idle during the read as well.
        samples += [1] * round((get_sim_time('ns') - begin) * CLOCK_HZ / 1e9 / STEP)
    got = decoded(samples)
    assert got == [fields(*c[0]) for c in cases], got


@cocotb.test(skip=oracle is None)
async def chip_ir_rc6_negative(dut):
    """A frame cut short and a bit without its middle edge: the chip flags
    them and sigrok gives no address and data. A leader of the wrong length
    is not a frame. A flipped bit changes the decoded value."""
    spi = await start(dut, 'ir_rc6_rx')
    good = (0, 1, 0xA53C, 16)

    async def play(wave):
        samples = []
        await send_to_chip(dut, spi, samples, wave + [(1, 8)])
        return await rx_words(spi), decoded(samples)

    got, seen = await play(waveform(0, 1, 0xA53C >> 1, 15))
    assert len(got) == 2 and got[1] == 0x8000 | 15 << 8 | 1, [hex(w) for w in got]
    assert seen == [(0, 1, None, None)], seen

    wave = waveform(*good)
    k = next(i for i, (level, n) in enumerate(wave) if i > 12 and level == 0 and n == 1)
    wave[k] = (0, 4)                          # a mark of 4 t inside the data
    got, seen = await play(wave)
    assert len(got) == 2 and got[1] & 0x8000, [hex(w) for w in got]
    assert fields(*good) not in seen, seen

    got, _ = await play([(0, 3)] + waveform(*good)[1:])
    assert got == [], [hex(w) for w in got]

    got, seen = await play(waveform(0, 1, 0xA53C ^ 0x100, 16))
    assert got == rx_words_of(0, 1, 0xA43C, 16)
    assert seen == [(0, 1, 0xA4, 0x3C)], seen

    got, seen = await play(waveform(*good))
    assert got == rx_words_of(*good) and seen == [fields(*good)], (got, seen)
